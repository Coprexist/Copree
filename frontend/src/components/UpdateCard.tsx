/**
 * 版本与更新卡片（管理面板「通用」页）。
 *
 * 网页版（docker/源码部署）与桌面版共用这一张卡，区别只在「怎么升到这个版本」：
 * - docker：给 compose 命令（复制即用）；
 * - desktop：给安装包直链（后端按本机平台挑好的那个资产）；
 * - source：给 git pull。
 *
 * 判定全部来自 /api/system/update-status，卡片自己不算版本号——比较逻辑只有
 * utils/pure/version.py 一处，前端重复实现一次就是两套规则。
 */
import { useState } from 'react'
import { Check, Copy, Download, ExternalLink, FileText, History, RefreshCw } from 'lucide-react'
import Card from './ui/Card'
import Button from './ui/Button'
import Badge from './ui/Badge'
import ReleaseNotesDialog from './ReleaseNotesDialog'
import { useT, useLang } from '../i18n/I18nContext'
import { getLangMeta } from '../i18n/languages'
import { useRuntimeInfo } from '../hooks/useAppVersion'
import { useUpdateStatus } from '../hooks/useUpdateStatus'
import { useReleaseNotes } from '../hooks/useReleaseNotes'
import { useAuth } from '../context/AuthContext'
import { copyText } from '../utils/clipboard'
import { formatRelativeTime, parseServerDate } from '../utils/time'

const DOCKER_CMD = 'docker compose pull && docker compose up -d'
/** 上游没给出链接时的兜底（离线检查失败时仍能手动去发布页看一眼） */
const RELEASES_PAGE = 'https://github.com/Coprexist/Copree-Releases/releases/latest'
const SOURCE_CMD = 'git pull && docker compose up -d --build'

function errorText(code: string, t: (key: string) => string): string {
  switch (code) {
    case 'timeout': return t('update:errorTimeout')
    case 'unreachable': return t('update:errorUnreachable')
    case 'rate_limited': return t('update:errorRateLimited')
    case 'not_found': return t('update:errorNotFound')
    case 'bad_response': return t('update:errorBadResponse')
    case 'disabled': return t('update:errorDisabled')
    default: return t('update:errorGeneric')
  }
}

/** 一行命令 + 复制按钮：升级指引里唯一需要用户动手的地方，别让他手抄 */
function CommandRow({ command }: { command: string }) {
  const t = useT()
  const [copied, setCopied] = useState(false)

  return (
    <div className="flex items-center gap-2 rounded-control border border-border bg-elevated px-3 py-2">
      <code className="min-w-0 flex-1 overflow-x-auto whitespace-pre font-mono text-xs text-textSecondary">
        {command}
      </code>
      <button
        type="button"
        onClick={async () => {
          if (await copyText(command)) {
            setCopied(true)
            setTimeout(() => setCopied(false), 1500)
          }
        }}
        className="inline-flex shrink-0 items-center gap-1 text-3xs text-textMuted transition-colors hover:text-textPrimary"
      >
        {copied ? <Check size={12} /> : <Copy size={12} />}
        {copied ? t('update:copied') : t('update:copy')}
      </button>
    </div>
  )
}

function VersionBlock({ label, value, highlight }: { label: string; value: string; highlight?: boolean }) {
  return (
    <div className="min-w-0">
      <div className="text-3xs uppercase tracking-wide text-textMuted">{label}</div>
      <div className={'text-sm font-semibold tabular-nums ' + (highlight ? 'text-accent-400' : 'text-textPrimary')}>
        {value}
      </div>
    </div>
  )
}

export default function UpdateCard({ className = '' }: { className?: string }) {
  const t = useT()
  const lang = useLang()
  const { version, build, migration, distribution } = useRuntimeInfo()
  const { status, loading, failed, refresh, setChannel } = useUpdateStatus(true)

  const current = status?.current || version

  // 「更新说明」的数据与管理台外壳共用同一份模块级缓存，这里只读；弹窗本身也只负责展示
  const { user } = useAuth()
  const { data: releaseNotes, loading: notesLoading, failed: notesFailed } = useReleaseNotes(user?.role === 'admin')
  const [notesOpen, setNotesOpen] = useState(false)
  const [notesMode, setNotesMode] = useState<'current' | 'history'>('current')
  const notesVersion = releaseNotes?.current || current
  const hasCurrentNotes = !!releaseNotes?.entries.some((entry) => entry.version === notesVersion)
  const hasAnyNotes = !!releaseNotes && releaseNotes.entries.length > 0
  // 空态：没有内容时按钮置灰并说明原因，而不是点了弹出一个空窗。
  // 分两档说：整个实例还没有任何说明 / 只有这一版没写——两者的下一步动作不同
  let notesHint = ''
  if (!releaseNotes) {
    if (notesLoading) notesHint = t('releaseNotes:loading')
    else if (notesFailed) notesHint = t('releaseNotes:unavailable')
  } else if (!hasAnyNotes) {
    notesHint = t('releaseNotes:noHistory')
  } else if (!hasCurrentNotes) {
    notesHint = t('releaseNotes:noNotes')
  }

  const hasUpdate = !!status?.has_update
  const disabled = !!status && !status.enabled
  const unreachable = !!status && !status.ok && !disabled

  let badge = <Badge tone="muted">{t('update:checking')}</Badge>
  if (disabled) badge = <Badge tone="muted">{t('update:disabled')}</Badge>
  else if (hasUpdate) badge = <Badge tone="accent">{t('update:updateAvailable')}</Badge>
  else if (status?.ok) badge = <Badge tone="mint">{t('update:upToDate')}</Badge>
  else if (unreachable || failed) badge = <Badge tone="muted">{t('update:cannotCheck')}</Badge>

  const openExternal = (url: string) => {
    if (url) window.open(url, '_blank', 'noopener,noreferrer')
  }

  return (
    <Card
      className={className}
      title={t('update:title')}
      icon={<RefreshCw size={16} className="text-primary-400" />}
      hint={t('update:hint')}
    >
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <VersionBlock label={t('update:current')} value={current ? 'v' + current : '—'} />
        <span className="text-textMuted">→</span>
        <VersionBlock
          label={t('update:latestLabel')}
          value={status?.latest ? 'v' + status.latest : '—'}
          highlight={hasUpdate}
        />
        <span className="ml-1">{badge}</span>
      </div>

      {/* 更新渠道：三态。auto 跟随当前版本，另外两个是显式锁定——内网想钉死在正式线时用。
          切换即时落库并立刻用返回的新状态覆盖，不用等下一次轮询。 */}
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs text-textSecondary">{t('update:channelTitle')}</span>
        {([
          { value: 'auto', label: t('update:channelAuto') },
          { value: 'stable', label: t('update:channelStable') },
          { value: 'beta', label: t('update:channelPreview') },
        ] as const).map((item) => (
          <Button
            key={item.value}
            size="sm"
            variant={status?.channel === item.value ? 'primary' : 'outline'}
            disabled={loading}
            onClick={() => void setChannel(item.value)}
          >
            {item.label}
          </Button>
        ))}
        <span className="text-3xs text-textMuted">
          {status?.channel === 'auto'
            ? t('update:channelAutoHint')
            : status?.effective_channel === 'beta'
              ? t('update:channelEffectiveBeta')
              : t('update:channelEffectiveStable')}
        </span>
      </div>

      {/* 另一条线上的更新：正式版用户可能想上预览，预览版用户也可能想回正式版。
          这里只提示、不替他决定，链接指向那条线的发布页。 */}
      {status?.alternate && (
        <div className="flex flex-wrap items-center gap-2 rounded-control border border-border bg-surface/60 px-3 py-2 text-xs">
          <span className="text-textSecondary">
            {t(
              status.alternate.channel === 'beta' ? 'update:alternatePreview' : 'update:alternateStable',
              { version: 'v' + status.alternate.version },
            )}
          </span>
          <button
            type="button"
            className="text-primary-400 hover:underline"
            onClick={() => openExternal(status.alternate?.url || RELEASES_PAGE)}
          >
            {t('update:alternateView')}
          </button>
        </div>
      )}

      {/* 构建标识：反馈定位用。版本号说明「哪一代」，这两项说明「哪一刻、库在哪一步」，
          三者合起来才能把一次反馈对到具体快照（只有版本号分不出两天的 preview）。 */}
      {(build || migration) && (
        <div className="mt-1 text-3xs font-mono text-textMuted">
          {build && <span>{t('update:buildId')} {build}</span>}
          {build && migration && <span className="mx-1">·</span>}
          {migration && <span>{t('update:migrationId')} {migration}</span>}
        </div>
      )}

      <div className="space-y-1 text-xs text-textMuted">
        {status?.published_at && (
          <div>{t('update:publishedAt', { date: parseServerDate(status.published_at).toLocaleDateString(getLangMeta(lang).locale) })}</div>
        )}
        {status?.checked_at && (
          <div>{t('update:checkedAt', { time: formatRelativeTime(status.checked_at, lang) })}</div>
        )}
        {status?.stale && <div className="text-accent-400">{t('update:staleHint')}</div>}
        {unreachable && <div>{errorText(status.error, t)}</div>}
        {disabled && <div>{t('update:disabledHint')}</div>}
        {failed && !status && <div>{t('update:cannotCheck')}</div>}
      </div>

      <div className="flex flex-wrap gap-2">
        <Button
          size="sm"
          variant="outline"
          icon={<RefreshCw size={14} />}
          loading={loading}
          onClick={() => void refresh()}
        >
          {loading ? t('update:checking') : t('update:checkNow')}
        </Button>
        {hasUpdate && distribution === 'desktop' && status?.download_url && (
          <Button
            size="sm"
            variant="primary"
            icon={<Download size={14} />}
            onClick={() => openExternal(status.download_url)}
          >
            {t('update:download')}
          </Button>
        )}
        {/* 打不开上游时也要给一条路：至少让管理员能手工去发布页看 */}
        <Button
          size="sm"
          variant="ghost"
          icon={<ExternalLink size={14} />}
          onClick={() => openExternal(status?.release_url || RELEASES_PAGE)}
        >
          {t('update:viewRelease')}
        </Button>
        {/* 「更新说明」看这一版能做什么；「更新历史」直接摊开历次说明。两者共用同一个弹窗，
            区别只是打开时定位到哪一版——列表里仍然可以切回去 */}
        <Button
          size="sm"
          variant="ghost"
          icon={<FileText size={14} />}
          disabled={!hasCurrentNotes}
          onClick={() => { setNotesMode('current'); setNotesOpen(true) }}
        >
          {t('releaseNotes:viewNotes')}
        </Button>
        <Button
          size="sm"
          variant="ghost"
          icon={<History size={14} />}
          disabled={!hasAnyNotes}
          onClick={() => { setNotesMode('history'); setNotesOpen(true) }}
        >
          {t('releaseNotes:viewHistory')}
        </Button>
        {notesHint && <p className="w-full text-3xs text-textMuted">{notesHint}</p>}
      </div>

      {hasUpdate && (
        <div className="space-y-2 rounded-control border border-border bg-surface/60 p-3">
          <div className="text-xs font-medium text-textSecondary">{t('update:upgradeTitle')}</div>
          {distribution === 'desktop' ? (
            <p className="text-xs text-textMuted">{t('update:upgradeDesktop')}</p>
          ) : distribution === 'docker' ? (
            <>
              <p className="text-xs text-textMuted">{t('update:upgradeDocker')}</p>
              <CommandRow command={DOCKER_CMD} />
            </>
          ) : (
            <>
              <p className="text-xs text-textMuted">{t('update:upgradeSource')}</p>
              <CommandRow command={SOURCE_CMD} />
            </>
          )}
        </div>
      )}

      {/* 上游 GitHub Release 的 notes 不再单独展示：同一份内容现在由仓库里的 release notes
          文件提供（不依赖上游可达性，也能带上「升级前要知道」）。status.notes 字段保留只为接口兼容。 */}

      <ReleaseNotesDialog
        open={notesOpen}
        data={releaseNotes}
        onClose={() => setNotesOpen(false)}
        initialMode={notesMode}
      />
    </Card>
  )
}
