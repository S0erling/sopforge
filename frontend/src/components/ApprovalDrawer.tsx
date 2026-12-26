import { Check, ClipboardCheck, X } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import type { ApprovalInboxItem, ResolveApprovalRequest } from '../types'
import { StatusBadge } from './StatusBadge'

interface ApprovalDrawerProps {
  approval: ApprovalInboxItem | null
  open?: boolean
  onClose?: () => void
  onResolve: (request: ResolveApprovalRequest) => Promise<void> | void
}

function payloadText(payload: unknown): string {
  if (typeof payload === 'string') return payload
  try {
    return JSON.stringify(payload ?? {}, null, 2)
  } catch {
    return String(payload)
  }
}

export function ApprovalDrawer({ approval, open = true, onClose, onResolve }: ApprovalDrawerProps) {
  const [mode, setMode] = useState<'original' | 'edited'>('original')
  const [editedText, setEditedText] = useState('')
  const [comment, setComment] = useState('')
  const [jsonError, setJsonError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  useEffect(() => {
    if (approval) {
      setMode('original')
      setEditedText(payloadText(approval.payload))
      setComment('')
      setJsonError(null)
    }
  }, [approval])

  const canSubmit = approval?.status === 'pending' && open && submitting === false
  const parsedEdited = useMemo(() => {
    if (approval?.allow_edit === true && mode === 'edited') {
      try {
        return JSON.parse(editedText) as unknown
      } catch {
        return undefined
      }
    }
    return undefined
  }, [approval?.allow_edit, editedText, mode])

  if (approval === null || open === false) return null

  const submit = async (decision: 'approved' | 'rejected') => {
    if (canSubmit === false) return

    let editedPayload: unknown
    if (decision === 'approved' && approval.allow_edit && mode === 'edited') {
      try {
        editedPayload = JSON.parse(editedText) as unknown
      } catch {
        setJsonError('JSON 格式无效，请修正后再提交')
        return
      }
      if (editedPayload === null) {
        setJsonError('编辑后的审批内容不能为 null')
        return
      }
    }

    setJsonError(null)
    setSubmitting(true)
    try {
      await onResolve({
        decision,
        comment,
        ...(editedPayload === undefined ? {} : { edited_payload: editedPayload }),
        auto_resume: true,
      })
    } catch (error) {
      setJsonError(error instanceof Error ? error.message : '审批提交失败')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <>
      <div className="drawer-backdrop" onClick={onClose} aria-hidden="true" />
      <aside className="drawer" role="dialog" aria-modal="true" aria-label="审批详情">
        <header style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 12 }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}><ClipboardCheck size={18} strokeWidth={1.5} /><h2 style={{ margin: 0, fontSize: 18 }}>审批详情</h2></div>
            <p className="muted font-mono" style={{ margin: '8px 0 0', fontSize: 11 }}>{approval.ticket_id}</p>
          </div>
          <button className="icon-button" type="button" onClick={onClose} aria-label="关闭审批详情"><X size={18} strokeWidth={1.5} /></button>
        </header>

        <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginTop: 20 }}>
          <StatusBadge status={approval.status} />
          <span className="muted" style={{ fontSize: 12 }}>{approval.workflow_name} · {approval.step_name}</span>
        </div>
        <section style={{ marginTop: 20 }}>
          <h3 style={{ margin: '0 0 8px', fontSize: 14 }}>审批提示</h3>
          <div className="surface-raised" style={{ borderRadius: 10, padding: 14, fontSize: 13, lineHeight: 1.7 }}>{approval.prompt}</div>
        </section>

        {approval.checklist.length > 0 ? <section style={{ marginTop: 20 }}>
          <h3 style={{ margin: '0 0 8px', fontSize: 14 }}>核对清单</h3>
          <ul style={{ margin: 0, padding: 0, listStyle: 'none', display: 'grid', gap: 8 }}>
            {approval.checklist.map((item) => <li key={item} style={{ display: 'flex', gap: 8, alignItems: 'flex-start', color: 'var(--text-secondary)', fontSize: 13 }}><Check size={15} strokeWidth={1.5} color="var(--text-muted)" /><span>{item}</span></li>)}
          </ul>
        </section> : null}

        <section style={{ marginTop: 20 }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 8 }}>
            <h3 style={{ margin: 0, fontSize: 14 }}>待审内容</h3>
            {approval.allow_edit ? <div style={{ display: 'flex', gap: 4 }}>
              <button type="button" className={`button ${mode === 'original' ? 'button-secondary' : 'button-quiet'}`} onClick={() => { setMode('original'); setJsonError(null) }}>原样通过</button>
              <button type="button" className={`button ${mode === 'edited' ? 'button-secondary' : 'button-quiet'}`} onClick={() => { setMode('edited'); setJsonError(null) }}>修改后通过</button>
            </div> : null}
          </div>
          {approval.allow_edit ? <p className="muted" style={{ margin: '0 0 8px', fontSize: 12 }}>允许编辑审批 payload，提交前会校验 JSON 结构</p> : <p className="muted" style={{ margin: '0 0 8px', fontSize: 12 }}>该审批仅支持只读查看，无法编辑审批内容</p>}
          {approval.allow_edit && mode === 'edited' ? <>
            <textarea className="textarea font-mono" rows={13} value={editedText} onChange={(event) => { setEditedText(event.target.value); setJsonError(null) }} aria-label="编辑审批内容" />
            <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: 6, fontSize: 11 }}>
              <span className={jsonError ? 'danger-text' : 'muted'} role={jsonError ? 'alert' : undefined}>{jsonError ?? (parsedEdited === undefined ? '等待 JSON 校验' : 'JSON 格式有效')}</span>
              <span className="muted font-mono">JSON</span>
            </div>
          </> : <pre className="surface-raised font-mono" style={{ margin: 0, borderRadius: 10, padding: 14, overflow: 'auto', maxHeight: 260, whiteSpace: 'pre-wrap', color: 'var(--text-secondary)', fontSize: 12 }}>{payloadText(approval.payload)}</pre>}
        </section>

        <section style={{ marginTop: 20 }}>
          <label className="label" htmlFor="approval-comment">审核意见</label>
          <textarea id="approval-comment" className="textarea" rows={3} value={comment} onChange={(event) => setComment(event.target.value)} placeholder="补充本次审核的判断依据" />
        </section>

        {jsonError && !(approval.allow_edit && mode === 'edited') ? <p className="danger-text" role="alert" style={{ margin: '16px 0 0', fontSize: 12 }}>{jsonError}</p> : null}
        <footer style={{ display: 'flex', gap: 8, justifyContent: 'flex-end', marginTop: 24, paddingTop: 16, borderTop: '1px solid var(--line)' }}>
          <button type="button" className="button button-danger" onClick={() => void submit('rejected')} disabled={canSubmit === false}>驳回</button>
          <button type="button" className="button button-primary" onClick={() => void submit('approved')} disabled={canSubmit === false}>{submitting ? '提交中' : '批准并继续'}</button>
        </footer>
      </aside>
    </>
  )
}
