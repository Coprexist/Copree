/**
 * 创建 AI 的整页流程 —— 入口三选一 + 左助手右表单。
 *
 * 对话、表单、档位三样塞一个弹窗太挤，所以整页做：没选草稿时是入口面板，
 * 选完就地换成编辑器（同一路由，不跳转）。表单提交仍走既有的 POST /agents，
 * 这一页只负责把「填」的一段做完整。
 *
 * 也是**唯一**的创建入口：设置向导那一步不再自己塞一个弹窗，而是跳到这页、
 * 创建完按 returnTo 回到原来那一步（流程不被打断，创建逻辑也只剩这一份）。
 *
 * 第三个入口是「从聊天记录导入」：ChatImportPanel 只做「选来源 → 预览 → 确认」，
 * 确认后创建草稿并把 import_id 挂上去，直接进创建助手（左对话、右表单）。
 * 提炼人设从「导入前的必经步骤」变成了助手在对话里做的事；导入资料以摘要形式
 * 进创建助手的上下文，正文由后端的 search_import 工具按需检索。
 * **建成之后**才把那段历史写进这个 AI 与创建者的私信（/chat-import/apply）——
 * 顺序不能反，AI 得先有 id，历史才有地方落。
 */
import { useEffect, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import CreateAgentPanel from '../components/CreateAgentPanel'
import CreationDraftPicker from '../components/agent-create/CreationDraftPicker'
import ChatImportPanel, { type ResolvedImport } from '../components/agent-create/ChatImportPanel'
import SoulImportDialog from '../components/agent-create/SoulImportDialog'
import { compactDraftOnLeave, createDraft, patchDraft, type CreationDraft } from '../components/agent-create/creationApi'
import { api } from '../api/client'
import { useT } from '../i18n/I18nContext'
import { CHAT_REFRESH_EVENT } from '../constants'

export default function AgentCreatePage() {
  const t = useT()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const [draft, setDraft] = useState<CreationDraft | null>(null)
  const [plain, setPlain] = useState(false)
  const [importing, setImporting] = useState(false)
  // 灵魂档案导入：那份文件本身就是一个完整的 AI，导完即建好，不经过表单
  const [importingSoul, setImportingSoul] = useState(false)
  // 还没落库的导入材料：草稿上只挂 import_id，这份 transcript 只在「草稿建不出来」
  // 的兜底路径里用（旧 apply 仍认 transcript 参数）
  const [resolved, setResolved] = useState<ResolvedImport | null>(null)

  // 从别处（设置向导）跳来的：创建完、取消都回那个地址；常规入口回 AI 列表
  const backTo = params.get('returnTo') || '/agents'
  const backToList = () => navigate(backTo)

  // 离开创建页时让后端 compact：会话内保留是为了 prompt 前缀命中缓存，
  // 退出后缓存必然失效，压缩是纯收益。用 ref 读最新草稿，避免闭包拿到旧状态。
  const draftRef = useRef<CreationDraft | null>(null)
  draftRef.current = draft
  // 建号成功后 onCreated 会走到 finish：这一页的 draft state 不跟着变成 created，
  // 所以另记一笔——已经建成的草稿不该再 compact（后端会在创建事务里收尾）
  const createdRef = useRef(false)
  const leaveTimerRef = useRef<number | null>(null)
  useEffect(() => {
    const id = draft?.id
    if (!id) return
    // StrictMode 开发环境会「假卸载再挂载」：cleanup 里不立刻发，延迟 300ms；
    // 重新挂载时清掉定时器。否则一进页面就 compact，前缀立刻被重写、缓存全废
    if (leaveTimerRef.current !== null) { clearTimeout(leaveTimerRef.current); leaveTimerRef.current = null }
    let sent = false
    const send = () => {
      if (sent) return
      sent = true
      if (leaveTimerRef.current !== null) { clearTimeout(leaveTimerRef.current); leaveTimerRef.current = null }
      // 只 compact 还在填的那张：已建好的草稿由后端在创建事务里收尾
      if (draftRef.current?.status === 'open' && !createdRef.current) compactDraftOnLeave(id)
    }
    // 整页卸载（关闭/刷新）时 pagehide 更可靠；SPA 路由离开靠下面的 cleanup 兜底
    window.addEventListener('pagehide', send)
    return () => {
      window.removeEventListener('pagehide', send)
      leaveTimerRef.current = window.setTimeout(send, 300)
    }
  }, [draft?.id])

  const finish = async (agent?: { id: number; name: string }) => {
    if (agent) createdRef.current = true
    if (resolved && agent) {
      try {
        // 迁移期两边都带：旧后端（ApplyRequest）仍要求 transcript 必填，新后端按 import_id
        // 从 import_sessions 取、把 transcript 当兼容参数忽略。等后端的 apply 完全改成
        // import_id 读，这里再删掉 transcript（几 MB 的重复上传就到头了）
        const payload: Record<string, unknown> = {
          agent_id: agent.id,
          transcript: resolved.transcript,
        }
        if (resolved.import_id) payload.import_id = resolved.import_id
        await api.post('/chat-import/apply', payload)
      } catch (err: any) {
        // AI 已经建好了，只是历史没落地：把它说出来，别让用户以为导进去了
        window.alert(t('modal:importApplyFailed').replace('{err}', err?.message || ''))
      }
    }
    // 新 AI 会带一条私聊开场，导入的历史也进了那个会话，侧栏要重拉列表
    window.dispatchEvent(new CustomEvent(CHAT_REFRESH_EVENT))
    backToList()
  }

  if (importingSoul) {
    return (
      <SoulImportDialog
        onClose={() => setImportingSoul(false)}
        onImported={async () => {
          setImportingSoul(false)
          await finish()
        }}
      />
    )
  }

  if (importing) {
    return (
      <ChatImportPanel
        onBack={() => setImporting(false)}
        onReady={async (r) => {
          setResolved(r)
          // 这一段是两次网络往返（建草稿 + 挂 import_id）：期间留在导入面板，
          // 它的确认按钮有 loading；等草稿就绪再一起切走，别让用户看见草稿列表闪一下
          let fresh: CreationDraft
          try {
            fresh = await createDraft()
          } catch {
            // 草稿存不下也不该挡住创建：直接进空表单，历史照样带着（走 transcript 兜底）
            setPlain(true)
            setImporting(false)
            return
          }
          if (r.import_id) {
            try {
              fresh = await patchDraft(fresh.id, { import_id: r.import_id })
            } catch {
              // 挂不上 import_id 也照样进创建助手：这个 AI 仍能建，
              // 只是导入资料不进上下文，建成后走 transcript 兜底落历史
            }
          }
          // 两条 state 同一批更新：draft 有值 + importing 关掉，一次渲染直接进创建助手
          setDraft(fresh)
          setImporting(false)
        }}
      />
    )
  }

  if (!draft && !plain) {
    return (
      <CreationDraftPicker
        onPick={setDraft}
        onPlain={() => setPlain(true)}
        onImport={() => setImporting(true)}
        onImportSoul={() => setImportingSoul(true)}
      />
    )
  }

  return (
    <CreateAgentPanel
      draft={draft}
      onClose={backToList}
      onCreated={finish}
    />
  )
}
