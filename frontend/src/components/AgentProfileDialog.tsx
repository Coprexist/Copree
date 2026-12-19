import { useRef, useState } from 'react'
import { Bot, X } from 'lucide-react'
import { api } from '../api/client'
import { useT } from '../i18n/I18nContext'
import { useScrollEdges, scrollFadeClass } from '../hooks/useScrollEdges'
import { Dialog, DialogFooter, EditableText, IconButton, PageHeader, SaveButton } from './ui'
import AvatarImage from './ui/AvatarImage'
import AvatarEditor from './AvatarEditor'
import StatusColorPicker from './shared/StatusColorPicker'
import { notifyFail } from '../utils/toast'

/** 资料弹窗只关心这几项，别把整份 agent 拖进来 */
export interface AgentProfileData {
  id: number
  name: string
  bio: string | null
  status_text: string | null
  /** 个性状态的颜色：和简介、状态一样属于「人设可见信息」，编辑入口放在这里 */
  status_color: string | null
  avatar_url: string | null
}

interface Props {
  agent: AgentProfileData
  onClose: () => void
  /** 保存成功：把后端返回的最新 AI 交回去，父级直接替换，不必再拉一次 */
  onSaved: (agent: any) => void
  /** 头像单独上传（服务端立刻生效），父级要同步这份 url */
  onAvatarChanged?: (url: string) => void
}

/**
 * AI 的资料编辑弹窗：与「我的 → 编辑资料」同构。
 *
 * 点头像进来就是为了改资料，不是直接跳到「从个人空间选择 / 上传新图片 / 官方素材」
 * 那个选图器——那是「换头像」这一步该做的事，点这里的头像或「更换头像」才进。
 *
 * 三个字段都是「显示现有内容 + 铅笔点开」（EditableText 受控模式），
 * 保存统一走底部 SaveButton + DialogFooter。
 */
export default function AgentProfileDialog({ agent, onClose, onSaved, onAvatarChanged }: Props) {
  const t = useT()
  const [name, setName] = useState(agent.name)
  const [bio, setBio] = useState(agent.bio || '')
  const [statusText, setStatusText] = useState(agent.status_text || '')
  const [statusColor, setStatusColor] = useState(agent.status_color || '')
  const [avatarUrl, setAvatarUrl] = useState(agent.avatar_url || '')
  // 点头像先看大的（手机全屏、桌面居中卡片），「更新头像」再进选图器
  const [editorOpen, setEditorOpen] = useState(false)
  const [saving, setSaving] = useState(false)
  // 弹窗头/尾与「AI 本体设置」同一套：头部 top-bar、内容区两端渐隐、底部 modal-footer
  const bodyRef = useRef<HTMLDivElement>(null)
  const bodyEdges = useScrollEdges(bodyRef)

  const dirty =
    name.trim() !== agent.name ||
    bio !== (agent.bio || '') ||
    statusText !== (agent.status_text || '') ||
    statusColor !== (agent.status_color || '')

  const handleUpload = async (blob: Blob) => {
    const ext = blob.type === 'image/gif' ? 'gif' : blob.type === 'image/png' ? 'png' : 'jpg'
    const res = await api.upload(`/agents/${agent.id}/avatar`, new File([blob], `avatar.${ext}`, { type: blob.type || 'image/jpeg' }))
    setAvatarUrl(res.avatar_url)
    onAvatarChanged?.(res.avatar_url)
    return res.avatar_url as string
  }

  const handleSave = async () => {
    if (!name.trim() || saving) return
    setSaving(true)
    try {
      const data = await api.put(`/agents/${agent.id}/config`, {
        name: name.trim(),
        bio: bio || null,
        status_text: statusText || null,
        status_color: statusColor || null,
      })
      onSaved(data)
    } catch (err: any) {
      notifyFail(err?.message || err?.detail || t('error:saveFailed'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <Dialog onClose={onClose} className="flex items-center justify-center p-4">
      <div
        className="bg-surface rounded-dialog border border-border w-full max-w-sm elev-2xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <PageHeader title={t('agentDetail:editProfileTitle')}>
          <IconButton icon={<X size={16} />} label={t('common:close')} size="sm" onClick={onClose} />
        </PageHeader>

        <div ref={bodyRef} className={`${scrollFadeClass(bodyEdges)} p-5 space-y-4 max-h-[70vh] overflow-y-auto`}>
          {/* 头像：与「我的 → 编辑资料」同一个布局（大圆 + 下面一行换头像） */}
          <div className="flex flex-col items-center gap-2">
            <button
              type="button"
              onClick={() => setEditorOpen(true)}
              className="w-20 h-20 rounded-full bg-primary-500/10 grid place-items-center overflow-hidden border-2 border-border transition-opacity hover:opacity-80"
              aria-label={t('agentDetail:changeAvatar')}
            >
              <AvatarImage
                src={avatarUrl}
                alt={name}
                className="w-full h-full object-cover"
                fallback={<Bot size={32} className="text-primary-400" />}
              />
            </button>
          </div>

          <div>
            <label className="block text-xs font-medium text-textSecondary mb-1">{t('modal:agentNameLabel')}</label>
            <EditableText value={name} onChange={setName} emptyText={agent.name} placeholder={t('modal:agentNameLabel')} />
          </div>

          <div>
            <label className="block text-xs font-medium text-textSecondary mb-1">{t('agentDetail:bioLabel')}</label>
            <EditableText
              multiline
              rows={3}
              value={bio}
              onChange={setBio}
              clampLines={4}
              emptyText={t('agentDetail:bioPlaceholder')}
              placeholder={t('agentDetail:bioPlaceholder')}
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-textSecondary mb-1">{t('agentDetail:statusTextLabel')}</label>
            <EditableText
              value={statusText}
              onChange={setStatusText}
              emptyText={t('agentDetail:statusTextPlaceholder')}
              placeholder={t('agentDetail:statusTextPlaceholder')}
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-textSecondary mb-1">{t('me:statusColorLabel')}</label>
            <StatusColorPicker value={statusColor} onChange={setStatusColor} />
          </div>
        </div>

        <DialogFooter block>
          <SaveButton saving={saving} disabled={!dirty || !name.trim()} onClick={() => void handleSave()} />
        </DialogFooter>
      </div>

      {editorOpen && (
        <AvatarEditor
          url={avatarUrl || null}
          onUpload={handleUpload}
          onClose={() => setEditorOpen(false)}
          title={t('agentDetail:changeAvatar')}
        />
      )}
    </Dialog>
  )
}
