/**
 * 「反馈问题」弹窗 —— 管理台右上角与概览页页脚共用同一个出口。
 *
 * 只放两条真有人值守的路，且顺序固定：先 Issue，后加群。
 * Issue 排在上面不是因为它「官方」，而是只有它可追踪——同一个人隔三个月再遇到同一问题，
 * 搜得到的是 issue，不是三个月前群聊里的那一句回答。群里给的是「现在就有个人回你」，
 * 这个取舍写进第二条的说明里，别让人以为两者等价。
 *
 * 打开方式是命令式的（openFeedback()），和 confirmAsync 同一套：
 * 出口有两个入口、分处两个组件，把弹窗状态挂在页面上就变成"两个各自的状态"。
 */
import { useEffect, useState } from 'react'
import { ArrowUpRight, Check, Copy, Github, MessagesSquare } from 'lucide-react'
import Modal from './ui/Modal'
import { useT } from '../i18n/I18nContext'
import { COMMUNITY_QQ_GROUP, ISSUES_URL } from '../constants'
import { copyText } from '../utils/clipboard'

let isOpen = false
const listeners = new Set<() => void>()
const notify = () => listeners.forEach((fn) => fn())

/** 任意组件里调用即可打开（右下角/右上角/页脚都是这一条路） */
export function openFeedback() {
  if (isOpen) return
  isOpen = true
  notify()
}

function closeFeedback() {
  isOpen = false
  notify()
}

/** 全局弹窗宿主：在管理台外壳挂一次 */
export function FeedbackHost() {
  const [, force] = useState(0)
  // 订阅放 effect：写在渲染体里会每次渲染往 Set 塞一个永不摘除的监听
  useEffect(() => {
    const listener = () => force((n) => n + 1)
    listeners.add(listener)
    return () => { listeners.delete(listener) }
  }, [])
  return <FeedbackDialog open={isOpen} onClose={closeFeedback} />
}

export default function FeedbackDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const t = useT()
  const [copied, setCopied] = useState(false)

  // 复制成功才亮「已复制」：http 部署下剪贴板可能不可用，静默假装成功比失败更糟
  const copyGroupNumber = async () => {
    if (!(await copyText(COMMUNITY_QQ_GROUP.number))) return
    setCopied(true)
    window.setTimeout(() => setCopied(false), 1600)
  }

  return (
    <Modal open={open} onClose={onClose} title={t('admin:feedbackTitle')} size="sm">
      <div className="space-y-2">
        {/* 第一条：提 Issue（首选，可追踪） */}
        <a
          href={ISSUES_URL}
          target="_blank"
          rel="noreferrer"
          className="card card-interactive flex items-start gap-3 p-3 group"
        >
          <span className="w-9 h-9 rounded-card bg-primary-500/10 text-primary-400 grid place-items-center shrink-0">
            <Github size={17} />
          </span>
          <span className="min-w-0 flex-1">
            <span className="flex items-center gap-1.5 text-sm font-medium">
              {t('admin:feedbackIssue')}
              <span className="chip chip-primary">{t('admin:feedbackPreferred')}</span>
            </span>
            <span className="mt-1 block text-2xs leading-relaxed text-textMuted">{t('admin:feedbackIssueDesc')}</span>
          </span>
          <ArrowUpRight size={14} className="mt-1 shrink-0 text-textMuted transition-colors group-hover:text-primary-400" />
        </a>

        {/* 第二条：加群（即时有人答，但答案留不住） */}
        <div className="card flex items-start gap-3 p-3">
          <span className="w-9 h-9 rounded-card bg-mint-500/12 text-mint-400 grid place-items-center shrink-0">
            <MessagesSquare size={17} />
          </span>
          <div className="min-w-0 flex-1">
            <div className="text-sm font-medium">{t('admin:feedbackGroup')}</div>
            <div className="mt-1 text-2xs leading-relaxed text-textMuted">{t('admin:feedbackGroupDesc')}</div>
            <div className="mt-2 flex flex-wrap items-center gap-1.5">
              <span className="text-xs text-textSecondary">{COMMUNITY_QQ_GROUP.name}</span>
              <span className="text-xs text-textMuted" aria-hidden>·</span>
              <code className="rounded-chip bg-elevated px-1.5 py-0.5 text-xs font-mono tabular-nums">{COMMUNITY_QQ_GROUP.number}</code>
              <button type="button" onClick={copyGroupNumber} className="btn btn-xs btn-outline">
                {copied ? <Check size={12} /> : <Copy size={12} />}
                {copied ? t('common:copied') : t('common:copy')}
              </button>
            </div>
          </div>
        </div>
      </div>
    </Modal>
  )
}
