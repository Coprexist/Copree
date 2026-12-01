/**
 * 管理员登录后自动弹一次「更新说明」。
 *
 * 为什么挂在 Layout、而不是管理台：他刚更新完打开的是首页或聊天页，也该看到这一版能做什么。
 * 「是不是管理员」在登录态里，与当前在哪一页无关——界面位置不该成为判断条件。
 * 该不该弹仍由后端算（pending 非空才弹），这里只决定什么时候把它摆出来。
 */
import { useEffect, useRef, useState } from 'react'
import { useReleaseNotes } from '../hooks/useReleaseNotes'
import ReleaseNotesDialog from './ReleaseNotesDialog'

export default function AdminReleaseNotesPrompt({ enabled }: { enabled: boolean }) {
  const { data } = useReleaseNotes(enabled)
  const [open, setOpen] = useState(false)
  // 本次进入整站只自动弹一次：关掉后 pending 由后端清，刷新或重登才可能再问一次
  const prompted = useRef(false)

  useEffect(() => {
    if (!enabled || prompted.current || !data?.pending) return
    // 当前版本没有说明文件就不弹：宁可少一次提示，也不要弹一个空壳
    if (!data.entries.some((entry) => entry.version === data.current)) return
    prompted.current = true
    setOpen(true)
  }, [enabled, data])

  if (!enabled) return null
  return (
    <ReleaseNotesDialog
      open={open}
      data={data}
      onClose={() => setOpen(false)}
      initialMode="current"
    />
  )
}
