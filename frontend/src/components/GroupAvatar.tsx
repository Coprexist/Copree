/** 群聊头像组件：默认图标 / 成员网格 / 自定义图片，含缩略图与失败占位 */
import { Users } from 'lucide-react'
import AvatarImage from './ui/AvatarImage'

export interface GroupAvatarData {
  avatar_mode?: string
  avatar_url?: string | null
  member_avatars?: string[]
  include_ai_in_avatar?: boolean
}

function GroupFallback({ size }: { size: number }) {
  return (
    <div className="w-full h-full bg-primary-500/10 flex items-center justify-center">
      <Users size={size} className="text-primary-400/70" />
    </div>
  )
}

/** 侧边栏群聊头像（w-9 h-9） */
export function GroupAvatarGroup({ g }: { g: GroupAvatarData }) {
  const mode = g.avatar_mode || 'default'
  const avatars = g.member_avatars || []

  if (mode === 'custom' && g.avatar_url) {
    return (
      <div className="w-9 h-9 rounded-control overflow-hidden shrink-0 bg-elevated">
        <AvatarImage key={g.avatar_url} src={g.avatar_url} alt="" className="w-full h-full object-cover" fallback={<GroupFallback size={14} />} />
      </div>
    )
  }

  if (mode === 'default') {
    return (
      <div className="w-9 h-9 rounded-control bg-primary-500/10 flex items-center justify-center shrink-0">
        <Users size={14} className="text-primary-400/70" />
      </div>
    )
  }

  // members 模式：2×2 网格
  if (avatars.length === 0) {
    return (
      <div className="w-9 h-9 rounded-control bg-primary-500/10 flex items-center justify-center shrink-0">
        <Users size={14} className="text-primary-400/70" />
      </div>
    )
  }
  return (
    <div className="w-9 h-9 rounded-control bg-elevated grid grid-cols-2 grid-rows-2 gap-px overflow-hidden shrink-0">
      {avatars.slice(0, 4).map((url, i) => (
        <div key={i} className="bg-canvas flex items-center justify-center">
          <AvatarImage src={url} alt="" className="w-full h-full object-cover" fallback={<GroupFallback size={8} />} />
        </div>
      ))}
      {avatars.length < 4 && Array.from({ length: 4 - avatars.length }).map((_, i) => (
        <div key={`empty-${i}`} className="bg-canvas flex items-center justify-center">
          <Users size={8} className="text-textMuted/40" />
        </div>
      ))}
    </div>
  )
}

/** 聊天头部群聊头像（w-8 h-8），带点击回调 */
export function GroupAvatarHeader({
  g,
  onClick,
}: {
  g: GroupAvatarData
  onClick?: () => void
}) {
  const mode = g.avatar_mode || 'default'
  const icon = (
    <div className="w-8 h-8 rounded-control bg-primary-500/10 flex items-center justify-center shrink-0 cursor-pointer hover:opacity-80 transition-opacity">
      <Users size={14} className="text-primary-400/70" />
    </div>
  )

  return (
    <button onClick={onClick} className="shrink-0">
      {mode === 'custom' && g.avatar_url ? (
        <div className="w-8 h-8 rounded-control overflow-hidden shrink-0 bg-elevated cursor-pointer hover:opacity-80 transition-opacity">
          <AvatarImage key={g.avatar_url} src={g.avatar_url} alt="" className="w-full h-full object-cover" fallback={<GroupFallback size={14} />} />
        </div>
      ) : icon}
    </button>
  )
}
