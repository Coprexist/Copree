/**
 * 聊天内消息搜索：顶栏搜索栏与结果面板。
 *
 * 搜索覆盖当前会话全部历史，由后端返回按消息 id 倒序的命中、片段与总数。
 * 输入按关键词防抖请求；结果面板列出命中，点击或回车后通过 onSelectHit 通知 ChatView 定位。
 * 定位后结果面板收起，搜索栏与上下条按钮保留，Esc 或返回按钮关闭整个搜索。
 */
import { useCallback, useEffect, useRef, useState } from 'react'
import { ArrowLeft, ChevronDown, ChevronUp, Loader2, Search, X } from 'lucide-react'
import { api } from '../../api/client'
import { useT, useLang } from '../../i18n/I18nContext'
import { formatMessageTime } from '../../utils/time'
import { isImeComposing } from '../../utils/chatKeys'
import { notifyFail } from '../../utils/toast'
import {
  mergeSearchHits, normalizeSearchResponse, searchStepTarget, splitHighlights,
  SEARCH_DEBOUNCE_MS, SEARCH_PAGE_SIZE,
  type MessageSearchHit, type MessageSearchResponse,
} from '../../utils/messageSearch'

interface ChatSearchProps {
  conversationType: 'group' | 'dm'
  conversationId: number | string
  onClose: () => void
  onSelectHit: (hit: MessageSearchHit) => void
  onClearHit: () => void
}

export default function ChatSearch({
  conversationType, conversationId, onClose, onSelectHit, onClearHit,
}: ChatSearchProps) {
  const t = useT()
  const lang = useLang()
  const [query, setQuery] = useState('')
  const [submittedQuery, setSubmittedQuery] = useState('')
  const [results, setResults] = useState<MessageSearchHit[]>([])
  const [total, setTotal] = useState(0)
  const [hasMore, setHasMore] = useState(false)
  const [activeIndex, setActiveIndex] = useState<number | null>(null)
  const [panelOpen, setPanelOpen] = useState(false)
  const [loading, setLoading] = useState(false)
  const [loadingMore, setLoadingMore] = useState(false)
  const [failed, setFailed] = useState(false)
  const [reloadKey, setReloadKey] = useState(0)
  const inputRef = useRef<HTMLInputElement>(null)
  const barRef = useRef<HTMLDivElement>(null)
  const panelRef = useRef<HTMLDivElement>(null)
  const requestSeqRef = useRef(0)
  const loadingMoreRef = useRef(false)

  const basePath = conversationType === 'group' ? `/gm/${conversationId}` : `/dm/${conversationId}`
  const hasMatches = results.length > 0 && !failed

  useEffect(() => {
    inputRef.current?.focus()
  }, [])

  // 点击搜索栏与结果面板之外收起结果面板，保留搜索栏与当前命中
  useEffect(() => {
    if (!panelOpen) return
    const onDown = (event: PointerEvent) => {
      const target = event.target as Node | null
      if (!target) return
      if (barRef.current?.contains(target) || panelRef.current?.contains(target)) return
      setPanelOpen(false)
    }
    document.addEventListener('pointerdown', onDown)
    return () => document.removeEventListener('pointerdown', onDown)
  }, [panelOpen])

  // 关键词变化：防抖后请求第一页；清空输入时撤销旧结果与高亮
  useEffect(() => {
    const keyword = query.trim()
    const seq = ++requestSeqRef.current
    loadingMoreRef.current = false
    setLoadingMore(false)
    if (!keyword) {
      setLoading(false)
      setFailed(false)
      setSubmittedQuery('')
      setResults([])
      setTotal(0)
      setHasMore(false)
      setActiveIndex(null)
      setPanelOpen(false)
      onClearHit()
      return
    }
    setLoading(true)
    setFailed(false)
    setPanelOpen(true)
    onClearHit()
    const timer = setTimeout(() => {
      api.get<MessageSearchResponse>(
        `${basePath}/messages/search?q=${encodeURIComponent(keyword)}&limit=${SEARCH_PAGE_SIZE}`,
      ).then((raw) => {
        if (requestSeqRef.current !== seq) return
        const data = normalizeSearchResponse(raw)
        setSubmittedQuery(keyword)
        setResults(data.results)
        setTotal(data.total)
        setHasMore(data.has_more)
        setActiveIndex(null)
        setPanelOpen(true)
        onClearHit()
      }).catch((err) => {
        if (requestSeqRef.current !== seq) return
        console.error('搜索消息失败:', err)
        setSubmittedQuery(keyword)
        setResults([])
        setTotal(0)
        setHasMore(false)
        setActiveIndex(null)
        setFailed(true)
        setPanelOpen(true)
        onClearHit()
      }).finally(() => {
        if (requestSeqRef.current === seq) setLoading(false)
      })
    }, SEARCH_DEBOUNCE_MS)
    return () => clearTimeout(timer)
  }, [query, basePath, reloadKey, onClearHit])

  const loadMore = useCallback(async (): Promise<MessageSearchHit[]> => {
    if (loadingMoreRef.current || !hasMore || results.length === 0) return []
    const keyword = submittedQuery
    const beforeId = results[results.length - 1]?.id
    if (!keyword || beforeId == null) return []
    const seq = requestSeqRef.current
    loadingMoreRef.current = true
    setLoadingMore(true)
    try {
      const raw = await api.get<MessageSearchResponse>(
        `${basePath}/messages/search?q=${encodeURIComponent(keyword)}&limit=${SEARCH_PAGE_SIZE}&before_id=${beforeId}`,
      )
      if (requestSeqRef.current !== seq) return []
      const data = normalizeSearchResponse(raw)
      setResults((prev) => mergeSearchHits(prev, data.results))
      setTotal(data.total)
      setHasMore(data.has_more)
      return data.results
    } catch (err) {
      if (requestSeqRef.current === seq) {
        console.error('加载更多搜索结果失败:', err)
        notifyFail(t('chat:searchFailed'))
      }
      return []
    } finally {
      loadingMoreRef.current = false
      if (requestSeqRef.current === seq) setLoadingMore(false)
    }
  }, [basePath, hasMore, results, submittedQuery, t])

  const selectIndex = useCallback((index: number) => {
    const hit = results[index]
    if (!hit) return
    setActiveIndex(index)
    setPanelOpen(false)
    onSelectHit(hit)
  }, [results, onSelectHit])

  const step = useCallback(async (direction: -1 | 1) => {
    if (loading || results.length === 0) return
    let list = results
    let target = searchStepTarget(activeIndex, direction, list.length)
    if (target == null && direction > 0 && hasMore) {
      const incoming = await loadMore()
      if (incoming.length > 0) {
        list = mergeSearchHits(list, incoming)
        target = searchStepTarget(activeIndex, direction, list.length)
      }
    }
    if (target == null) return
    const hit = list[target]
    if (!hit) return
    setActiveIndex(target)
    setPanelOpen(false)
    onSelectHit(hit)
  }, [activeIndex, hasMore, loadMore, loading, onSelectHit, results])

  const handleKeyDown = (event: React.KeyboardEvent<HTMLInputElement>) => {
    if (isImeComposing(event)) return
    if (event.key === 'Escape') {
      event.preventDefault()
      event.stopPropagation()
      onClose()
      return
    }
    if (event.key === 'Enter') {
      event.preventDefault()
      void step(event.shiftKey ? -1 : 1)
    }
  }

  const showCount = hasMatches
  const prevDisabled = !hasMatches || loading || activeIndex == null || activeIndex <= 0
  const nextDisabled = !hasMatches || loading
    || (activeIndex != null && activeIndex >= results.length - 1 && !hasMore)

  return (
    <div className="absolute inset-0 z-overlay pointer-events-none">
      {/* 搜索栏覆盖聊天头部：左侧关闭，中间输入，右侧计数与上下条 */}
      <div
        ref={barRef}
        className="absolute inset-x-0 top-0 pointer-events-auto"
        style={{ paddingTop: 'env(safe-area-inset-top, 0px)' }}
      >
        <div className="top-bar h-14 flex items-center gap-1.5 pl-1 pr-2">
          <button
            type="button"
            onClick={onClose}
            className="icon-btn shrink-0"
            title={t('chat:searchClose')}
            aria-label={t('chat:searchClose')}
          >
            <ArrowLeft size={18} />
          </button>
          <div className="flex-1 min-w-0 flex items-center gap-1.5 h-9 px-3 rounded-full bg-canvas border border-border focus-within:border-primary-400 transition-colors">
            <Search size={15} className="shrink-0 text-textMuted" />
            <input
              ref={inputRef}
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onFocus={() => { if (submittedQuery) setPanelOpen(true) }}
              onClick={() => { if (submittedQuery) setPanelOpen(true) }}
              onKeyDown={handleKeyDown}
              placeholder={t('chat:searchPlaceholder')}
              aria-label={t('chat:searchPlaceholder')}
              autoComplete="off"
              spellCheck={false}
              className="flex-1 min-w-0 bg-transparent text-sm text-textPrimary placeholder:text-textMuted focus:outline-none"
            />
            {query && (
              <button
                type="button"
                onClick={() => { setQuery(''); inputRef.current?.focus() }}
                className="icon-btn icon-btn-quiet icon-btn-sm shrink-0"
                title={t('chat:searchClear')}
                aria-label={t('chat:searchClear')}
              >
                <X size={14} />
              </button>
            )}
          </div>
          {showCount && (
            <span className="shrink-0 text-xs text-textMuted tabular-nums whitespace-nowrap">
              {activeIndex != null
                ? `${activeIndex + 1}/${total}`
                : t('chat:searchResultCount', { count: total })}
            </span>
          )}
          <button
            type="button"
            onClick={() => { void step(-1) }}
            disabled={prevDisabled}
            className="icon-btn shrink-0"
            title={t('chat:searchPrevious')}
            aria-label={t('chat:searchPrevious')}
          >
            <ChevronUp size={18} />
          </button>
          <button
            type="button"
            onClick={() => { void step(1) }}
            disabled={nextDisabled}
            className="icon-btn shrink-0"
            title={t('chat:searchNext')}
            aria-label={t('chat:searchNext')}
          >
            <ChevronDown size={18} />
          </button>
        </div>
      </div>

      {/* 结果面板：浮在消息上方，不遮挡底部输入区 */}
      {panelOpen && query.trim() && (
        <div
          ref={panelRef}
          className="absolute inset-x-2 md:inset-x-4 pointer-events-auto elev-2xl bg-elevated border border-border rounded-card overflow-hidden flex flex-col"
          style={{
            top: 'var(--header-inset, 4rem)',
            maxHeight: 'calc(100% - var(--header-inset, 4rem) - var(--composer-inset, 0px) - 0.75rem)',
          }}
        >
          <div className="flex items-center gap-2 px-3 py-2 border-b border-border text-xs text-textMuted">
            <span className="min-w-0 truncate">
              {loading
                ? t('chat:searchLoading')
                : failed
                  ? ''
                  : submittedQuery && results.length === 0
                    ? ''
                    : t('chat:searchResultCount', { count: total })}
            </span>
            {loadingMore && <Loader2 size={12} className="animate-spin shrink-0" />}
          </div>
          <div className="overflow-y-auto min-h-0">
            {failed ? (
              <div className="px-4 py-6 text-center text-sm text-textMuted">
                <p>{t('chat:searchFailed')}</p>
                <button
                  type="button"
                  onClick={() => setReloadKey((key) => key + 1)}
                  className="btn btn-sm btn-outline mt-3"
                >
                  {t('chat:searchRetry')}
                </button>
              </div>
            ) : loading && results.length === 0 ? (
              <div className="flex items-center justify-center py-8 text-textMuted">
                <Loader2 size={18} className="animate-spin" />
              </div>
            ) : results.length === 0 ? (
              submittedQuery ? (
                <div className="px-4 py-8 text-center text-sm text-textMuted">{t('chat:searchEmpty')}</div>
              ) : null
            ) : (
              <>
                {results.map((hit, index) => (
                  <button
                    key={hit.id}
                    type="button"
                    onClick={() => selectIndex(index)}
                    // ui-standard-ignore: 整块可点的搜索结果行，含发送者、时间与两行片段
                    className={'w-full text-left px-3 py-2.5 border-b border-border last:border-b-0 transition-colors hover:bg-primary-500/10 ' + (index === activeIndex ? 'bg-primary-500/10' : '')}
                  >
                    <div className="flex items-center gap-2 text-xs min-w-0">
                      <span className="font-medium text-textPrimary truncate">{hit.sender_name}</span>
                      {hit.matched_in === 'attachment' && (
                        <span className="chip chip-primary shrink-0">{t('chat:searchAttachment')}</span>
                      )}
                      <span className="ml-auto shrink-0 text-textMuted">{formatMessageTime(hit.created_at, lang)}</span>
                    </div>
                    <div className="mt-1 text-sm text-textSecondary line-clamp-2 break-words">
                      {splitHighlights(hit.snippet, submittedQuery).map((part, partIndex) => (
                        part.hit
                          ? <mark key={partIndex} className="bg-amber-400/25 text-textPrimary rounded-[2px] px-0">{part.text}</mark>
                          : <span key={partIndex}>{part.text}</span>
                      ))}
                    </div>
                  </button>
                ))}
                {hasMore && (
                  <div className="p-2">
                    <button
                      type="button"
                      onClick={() => { void loadMore() }}
                      disabled={loadingMore}
                      className="btn btn-sm btn-outline w-full"
                    >
                      {loadingMore && <Loader2 size={12} className="animate-spin" />}
                      {t('chat:searchLoadMore')}
                    </button>
                  </div>
                )}
              </>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
