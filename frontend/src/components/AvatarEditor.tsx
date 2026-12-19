import { useEffect, useRef, useState } from 'react'
import { Bot, Camera, Download, X } from 'lucide-react'
import { useT } from '../i18n/I18nContext'
import { Button, Dialog, DialogFooter, IconButton, PageHeader } from './ui'
import AvatarPickerModal from './AvatarPickerModal'
import AvatarImage from './ui/AvatarImage'

interface AvatarEditorProps {
  /** 当前头像地址（没有就显示占位图标） */
  url: string | null
  /** 上传：返回新地址；选完图立刻生效，所以确认不是表单提交 */
  onUpload: (blob: Blob) => Promise<string>
  onClose: () => void
  title?: string
}

/**
 * 看头像 / 换头像：手机端整页铺开（头像占上方、底部两颗按钮），桌面端居中卡片。
 *
 * 为什么不直接弹选择器：点头像是「我想看看/换掉这张脸」，第一步该是看大的；
 * 「从个人空间选择 / 上传新图片 / 官方素材」是第二步的事，收在「更新头像」后面。
 *
 * 上传即生效（服务端当场就存了），所以底部两颗是「下载头像」（次要）与「更新头像」（主）——
 * 不是一个需要回滚的表单，也就没有「保存」。
 */
export default function AvatarEditor({ url, onUpload, onClose, title }: AvatarEditorProps) {
  const t = useT()
  const [preview, setPreview] = useState<string | null>(url)
  const [pickerOpen, setPickerOpen] = useState(false)
  const [uploading, setUploading] = useState(false)
  // 触屏设备一律整屏。不能用 md: 断点判：手机浏览器有时会按桌面视口（约 980px）
  // 渲染，断点会把手机判成桌面，留出一圈灰边——正是"说了全屏却还是卡片"的成因
  const [touch] = useState(() =>
    typeof window !== 'undefined' && !!window.matchMedia?.('(pointer: coarse)').matches)

  // 正方形取「可用宽高的较小边」：手机竖屏就是拉通左右的宽度，横屏 / 矮窗口退回高度，
  // 否则一条 aspect-square 在宽屏里会算出一张比视口还高的图，上下直接被裁掉
  const boxRef = useRef<HTMLDivElement>(null)
  const [side, setSide] = useState(0)
  useEffect(() => {
    const el = boxRef.current
    if (!el) return
    const update = () => setSide(Math.min(el.clientWidth, el.clientHeight))
    update()
    const ro = new ResizeObserver(update)
    ro.observe(el)
    return () => ro.disconnect()
  }, [])

  /** 下载当前头像：同源直接取 blob 存盘；外链（官方素材）取不到就退化成新窗口打开 */
  const handleDownload = async () => {
    if (!preview) return
    try {
      const res = await fetch(preview)
      if (!res.ok) throw new Error('fetch failed')
      const blob = await res.blob()
      const ext = blob.type.split('/')[1] || 'png'
      const objectUrl = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = objectUrl
      a.download = `avatar.${ext}`
      document.body.appendChild(a)
      a.click()
      a.remove()
      URL.revokeObjectURL(objectUrl)
    } catch {
      window.open(preview, '_blank', 'noopener')
    }
  }

  const handleUpload = async (blob: Blob) => {
    setUploading(true)
    try {
      const next = await onUpload(blob)
      setPreview(next)
      setPickerOpen(false)
    } finally {
      setUploading(false)
    }
  }

  return (
    <Dialog onClose={onClose} className={`flex items-center justify-center ${touch ? 'p-0' : 'p-4'}`}>
      {/* 触屏：铺满整屏（不留边、不带圆角）；指针设备：居中卡片 */}
      <div
        className={`relative bg-surface flex flex-col overflow-hidden ${touch
          ? 'w-full h-full'
          : 'w-[420px] max-w-[92vw] h-auto rounded-dialog border border-border elev-2xl'}`}
        onClick={(e) => e.stopPropagation()}
      >
        {/* 相框铺满整层（不止图片区）：顶栏之下到按钮底下都是同一张模糊图，
            所以图片区、操作条之间不会出现"又是灰又是白"的分界 */}
        {preview && (
          <AvatarImage
            src={preview}
            alt=""
            aria-hidden
            className="absolute inset-0 w-full h-full object-cover blur-2xl scale-110 opacity-50"
          />
        )}
        <PageHeader title={title ?? t('agentDetail:changeAvatar')}>
          <IconButton icon={<X size={16} />} label={t('common:close')} size="sm" onClick={onClose} />
        </PageHeader>

        {/* 正方形、左右拉通：微信 / QQ 点开头像都是这么给的——不套圆框、不额外留边。
            正方形取宽高的较小边，剩下的留白由背后的模糊图接管 */}
        <div ref={boxRef} className="relative flex-1 min-h-0 grid place-items-center overflow-hidden">
          <div
            className={side ? 'overflow-hidden elev-lg' : 'w-full aspect-square overflow-hidden elev-lg'}
            style={side ? { width: side, height: side } : undefined}
          >
            {preview
              ? <AvatarImage src={preview} alt="" className="w-full h-full object-cover" fallback={<div className="w-full h-full grid place-items-center"><Bot size={64} className="text-primary-400" /></div>} />
              : <div className="w-full h-full grid place-items-center"><Bot size={64} className="text-primary-400" /></div>}
          </div>
        </div>

        {/* 底栏不铺底色（bare），按钮直接浮在光影上；relative 是必须的——
            模糊层是 absolute，绝对定位元素会画在未定位元素之上，不给定位按钮就被蒙住 */}
        <DialogFooter bare className="relative [&>*]:flex-1">
          <Button variant="secondary" icon={<Download size={14} />} disabled={!preview} onClick={() => void handleDownload()}>
            {t('common:downloadAvatar')}
          </Button>
          <Button icon={<Camera size={14} />} disabled={uploading} onClick={() => setPickerOpen(true)}>
            {t('common:updateAvatar')}
          </Button>
        </DialogFooter>
      </div>

      {pickerOpen && (
        <AvatarPickerModal
          onUpload={handleUpload}
          onClose={() => setPickerOpen(false)}
          title={t('common:updateAvatar')}
        />
      )}
    </Dialog>
  )
}
