import { ArrowUpRight, ClipboardCheck } from 'lucide-react'
import { useMemo, useState } from 'react'
import { ApprovalDrawer } from '../components/ApprovalDrawer'
import { StatusBadge } from '../components/StatusBadge'
import type { ApprovalInboxItem, ResolveApprovalRequest } from '../types'

interface ApprovalsPageProps {
  approvals: ApprovalInboxItem[]
  onOpenRun: (runId: string) => void
  onResolve: (ticketId: string, request: ResolveApprovalRequest) => Promise<void> | void
}

export function ApprovalsPage({ approvals, onOpenRun, onResolve }: ApprovalsPageProps) {
  const [filter, setFilter] = useState<'pending' | 'approved' | 'rejected'>('pending')
  const [selected, setSelected] = useState<ApprovalInboxItem | null>(null)
  const filtered = useMemo(() => approvals.filter((item) => item.status === filter), [approvals, filter])
  return <div className="page-wrap"><header style={{ marginBottom: 24 }}><p className="muted" style={{ margin: '0 0 6px', fontSize: 12 }}>人工节点</p><h1 style={{ margin: 0, fontSize: 26, letterSpacing: '-0.03em' }}>审批队列</h1><p className="secondary" style={{ margin: '8px 0 0', fontSize: 13 }}>集中处理需要业务判断的步骤，意见会写入运行审计记录</p></header><section className="card" style={{ padding: 20 }}><div style={{ display: 'flex', gap: 4, marginBottom: 16, borderBottom: '1px solid var(--line)' }}>{(['pending', 'approved', 'rejected'] as const).map((status) => <button key={status} type="button" onClick={() => setFilter(status)} style={{ border: 0, borderBottom: filter === status ? '2px solid var(--accent)' : '2px solid transparent', background: 'transparent', padding: '9px 12px', color: filter === status ? 'var(--text)' : 'var(--text-muted)', fontSize: 12, fontWeight: filter === status ? 650 : 500 }}>{status === 'pending' ? '待审批' : status === 'approved' ? '已通过' : '已驳回'} <span className="tabular-nums">{approvals.filter((item) => item.status === status).length}</span></button>)}</div>{filtered.length > 0 ? <div style={{ display: 'grid', gap: 8 }}>{filtered.map((item) => <article key={item.ticket_id} className="surface-raised" style={{ borderRadius: 10, padding: 16, display: 'flex', alignItems: 'center', gap: 14 }}><div style={{ width: 36, height: 36, borderRadius: 10, background: 'var(--surface)', display: 'grid', placeItems: 'center', flexShrink: 0 }}><ClipboardCheck size={17} strokeWidth={1.5} /></div><div style={{ minWidth: 0, flex: 1 }}><div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}><strong style={{ fontSize: 14 }}>{item.step_name}</strong><StatusBadge status={item.status} /></div><div className="secondary" style={{ marginTop: 5, fontSize: 12 }}>{item.workflow_name} · {item.prompt}</div><div className="muted font-mono" style={{ marginTop: 6, fontSize: 10 }}>{item.ticket_id}</div></div><div style={{ display: 'flex', gap: 6, flexShrink: 0 }}><button type="button" className="button button-quiet" onClick={() => onOpenRun(item.run_id)}><ArrowUpRight size={14} strokeWidth={1.5} />运行</button>{item.status === 'pending' ? <button type="button" className="button button-primary" onClick={() => setSelected(item)}>处理</button> : null}</div></article>)}</div> : <div className="surface-raised" style={{ minHeight: 180, borderRadius: 10, display: 'grid', placeItems: 'center', color: 'var(--text-muted)', fontSize: 13 }}>{filter === 'pending' ? '当前没有待审批任务' : '暂无历史审批记录'}</div>}</section>{selected ? <ApprovalDrawer approval={selected} onClose={() => setSelected(null)} onResolve={async (request) => { await onResolve(selected.ticket_id, request); setSelected(null) }} /> : null}</div>
}
