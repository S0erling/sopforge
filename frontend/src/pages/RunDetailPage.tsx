import { ArrowLeft, Ban, CheckCircle2, RefreshCw, RotateCcw } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { apiClient } from '../api/client'
import { ApprovalDrawer } from '../components/ApprovalDrawer'
import { ArtifactPreview } from '../components/ArtifactPreview'
import { DagCanvas } from '../components/DagCanvas'
import { StatusBadge } from '../components/StatusBadge'
import type { ArtifactDetail, ApprovalInboxItem, ResolveApprovalRequest, RunDetailResponse, StepExecution } from '../types'

interface RunDetailPageProps {
  detail: RunDetailResponse
  onBack: () => void
  onRefresh: () => Promise<void> | void
  onResume: () => Promise<void> | void
  onCancel: () => Promise<void> | void
  onResolveApproval: (ticketId: string, request: ResolveApprovalRequest) => Promise<void> | void
}

type DetailTab = 'artifacts' | 'events' | 'inputs'

function dateTime(value?: string | null): string {
  if (value === undefined || value === null || value === '') return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN')
}

function jsonText(value: unknown): string {
  try { return JSON.stringify(value ?? {}, null, 2) } catch { return String(value) }
}

export function RunDetailPage({ detail, onBack, onRefresh, onResume, onCancel, onResolveApproval }: RunDetailPageProps) {
  const [selectedStepId, setSelectedStepId] = useState<string | null>(detail.steps[0]?.step_id ?? null)
  const [tab, setTab] = useState<DetailTab>('artifacts')
  const [approval, setApproval] = useState<ApprovalInboxItem | null>(detail.approvals.find((item) => item.status === 'pending') ?? null)
  const [selectedArtifactId, setSelectedArtifactId] = useState<string | null>(detail.artifacts[0]?.artifact_id ?? null)
  const [artifact, setArtifact] = useState<ArtifactDetail | null>(null)
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)
  const execution = useMemo(() => detail.steps.find((item) => item.step_id === selectedStepId) ?? null, [detail.steps, selectedStepId])
  const pendingApprovals = detail.approvals.filter((item) => item.status === 'pending')
  const progress = detail.run.step_counts.total > 0 ? (detail.run.step_counts.succeeded / detail.run.step_counts.total) * 100 : 0

  useEffect(() => {
    setApproval(detail.approvals.find((item) => item.status === 'pending') ?? null)
    if (detail.steps.some((item) => item.step_id === selectedStepId) === false) setSelectedStepId(detail.steps[0]?.step_id ?? null)
  }, [detail.approvals, detail.steps, selectedStepId])

  useEffect(() => {
    if (detail.artifacts.some((item) => item.artifact_id === selectedArtifactId) === false) {
      setSelectedArtifactId(detail.artifacts[0]?.artifact_id ?? null)
    }
  }, [detail.artifacts, selectedArtifactId])

  useEffect(() => {
    if (tab === 'artifacts') {
      if (selectedArtifactId === null) {
        setArtifact(null)
        return
      }
      let alive = true
      apiClient.getArtifact(selectedArtifactId).then((next) => { if (alive) setArtifact(next) }).catch(() => { if (alive) setArtifact(null) })
      return () => { alive = false }
    }
    setArtifact(null)
    return
  }, [selectedArtifactId, tab])

  const action = async (operation: () => Promise<void> | void) => {
    setBusy(true)
    setActionError(null)
    try {
      await operation()
    } catch (error) {
      setActionError(error instanceof Error ? error.message : '操作失败')
    } finally {
      setBusy(false)
    }
  }

  return <div className="page-wrap">{actionError ? <div role="alert" style={{ marginBottom: 16, padding: '10px 14px', borderRadius: 10, background: 'var(--danger-bg)', color: 'var(--danger-text)', fontSize: 12, display: 'flex', justifyContent: 'space-between', gap: 12 }}><span>{actionError}</span><button type="button" className="button button-quiet" onClick={() => setActionError(null)}>关闭</button></div> : null}<header style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 16, marginBottom: 20 }}><div><button type="button" className="button button-quiet" onClick={onBack} style={{ paddingLeft: 0 }}><ArrowLeft size={16} strokeWidth={1.5} />返回运行记录</button><div style={{ display: 'flex', alignItems: 'center', gap: 10, marginTop: 12 }}><h1 style={{ margin: 0, fontSize: 24, letterSpacing: '-0.03em' }}>{detail.run.workflow_name}</h1><StatusBadge status={detail.run.status} /></div><p className="muted font-mono" style={{ margin: '7px 0 0', fontSize: 11 }}>{detail.run.run_id} · 创建于 {dateTime(detail.run.created_at)}</p></div><div style={{ display: 'flex', gap: 8 }}><button type="button" className="button button-secondary" onClick={() => void action(onRefresh)} disabled={busy}><RefreshCw size={15} strokeWidth={1.5} />刷新</button>{detail.run.status === 'failed' || detail.run.status === 'waiting_approval' ? <button type="button" className="button button-secondary" onClick={() => void action(onResume)} disabled={busy}><RotateCcw size={15} strokeWidth={1.5} />续跑</button> : null}{detail.run.status === 'running' || detail.run.status === 'pending' || detail.run.status === 'waiting_approval' ? <button type="button" className="button button-danger" onClick={() => void action(onCancel)} disabled={busy}><Ban size={15} strokeWidth={1.5} />取消运行</button> : null}</div></header>

    <section className="card" style={{ padding: 20, marginBottom: 16 }}><div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 12 }}><div><div className="muted" style={{ fontSize: 12 }}>步骤完成度</div><div className="tabular-nums" style={{ marginTop: 5, fontSize: 20, fontWeight: 650 }}>{detail.run.step_counts.succeeded} / {detail.run.step_counts.total}</div></div><div style={{ textAlign: 'right' }}><div className="muted" style={{ fontSize: 12 }}>预算消耗</div><div className="tabular-nums" style={{ marginTop: 5, fontSize: 14, fontWeight: 600 }}>${detail.run.total_cost_usd.toFixed(2)} / ${detail.run.budget_usd.toFixed(2)}</div></div></div><div style={{ height: 6, borderRadius: 6, background: 'var(--surface-raised)', overflow: 'hidden', marginTop: 14 }}><div style={{ height: '100%', width: `${Math.min(100, progress)}%`, background: 'var(--accent)', borderRadius: 6 }} /></div><div style={{ display: 'flex', gap: 18, marginTop: 12, color: 'var(--text-muted)', fontSize: 11 }}><span className="tabular-nums">Token {detail.run.total_tokens.toLocaleString('zh-CN')}</span><span className="tabular-nums">待审批 {detail.run.pending_approvals_count}</span><span className="tabular-nums">产物 {detail.run.artifact_count}</span></div></section>

    {pendingApprovals.length > 0 ? <button type="button" className="card" onClick={() => setApproval(pendingApprovals[0])} style={{ width: '100%', padding: 16, marginBottom: 16, border: '1px solid var(--warning-bg)', background: 'var(--warning-bg)', color: 'var(--warning-text)', display: 'flex', alignItems: 'center', gap: 10, textAlign: 'left' }}><CheckCircle2 size={18} strokeWidth={1.5} /><span className="tabular-nums" style={{ flex: 1, fontSize: 13, fontWeight: 600 }}>有 {pendingApprovals.length} 项审批等待处理</span><span style={{ fontSize: 12 }}>打开审批</span></button> : null}

    <section className="section-grid"><div className="card" style={{ padding: 20 }}><div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 14 }}><div><h2 style={{ margin: 0, fontSize: 15 }}>执行 DAG</h2><p className="muted" style={{ margin: '4px 0 0', fontSize: 12 }}>点击步骤查看配置和输出</p></div></div><DagCanvas dag={detail.dag} workflow={detail.workflow} steps={detail.steps} selectedStepId={selectedStepId} onSelect={setSelectedStepId} height={390} /></div><StepInspector execution={execution} /></section>

    <section className="card" style={{ padding: 20, marginTop: 16 }}><div style={{ display: 'flex', gap: 4, borderBottom: '1px solid var(--line)', marginBottom: 16 }}><TabButton active={tab === 'artifacts'} onClick={() => setTab('artifacts')}>交付产物 (<span className="tabular-nums">{detail.artifacts.length}</span>)</TabButton><TabButton active={tab === 'events'} onClick={() => setTab('events')}>审计事件流 (<span className="tabular-nums">{detail.events.length}</span>)</TabButton><TabButton active={tab === 'inputs'} onClick={() => setTab('inputs')}>运行输入</TabButton></div>{tab === 'artifacts' ? <div style={{ display: 'grid', gap: 12 }}>{detail.artifacts.length > 0 ? <><div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>{detail.artifacts.map((item) => <button key={item.artifact_id} type="button" className={`button ${selectedArtifactId === item.artifact_id ? 'button-secondary' : 'button-quiet'}`} onClick={() => setSelectedArtifactId(item.artifact_id)}>{item.name}</button>)}</div>{artifact ? <ArtifactPreview artifact={artifact} /> : <p className="muted">正在载入产物</p>}</> : <EmptyState text="当前运行没有产物" />}</div> : null}{tab === 'events' ? <EventList events={detail.events} /> : null}{tab === 'inputs' ? <pre className="surface-raised font-mono" style={{ margin: 0, padding: 16, borderRadius: 10, minHeight: 150, overflow: 'auto', whiteSpace: 'pre-wrap', color: 'var(--text-secondary)', fontSize: 12 }}>{jsonText(detail.inputs)}</pre> : null}</section>
    {approval ? <ApprovalDrawer approval={approval} onClose={() => setApproval(null)} onResolve={async (request) => { await onResolveApproval(approval.ticket_id, request); setApproval(null) }} /> : null}
  </div>
}

function StepInspector({ execution }: { execution: StepExecution | null }) { return <aside className="card" style={{ padding: 20, minHeight: 300 }}><h2 style={{ margin: 0, fontSize: 15 }}>步骤检查器</h2>{execution ? <><div style={{ display: 'flex', gap: 8, alignItems: 'center', marginTop: 14 }}><StatusBadge status={execution.status} /><span className="font-mono muted" style={{ fontSize: 11 }}>{execution.step_id}</span></div><div className="split-grid" style={{ marginTop: 18, gap: 12 }}><SmallMetric label="Token" value={execution.tokens_used.toLocaleString('zh-CN')} /><SmallMetric label="成本" value={`$${execution.cost_usd.toFixed(4)}`} /><SmallMetric label="尝试次数" value={String(execution.attempt)} /><SmallMetric label="完成时间" value={dateTime(execution.finished_at)} /></div>{execution.error ? <div style={{ marginTop: 16, padding: 12, borderRadius: 10, background: 'var(--danger-bg)', color: 'var(--danger-text)', fontSize: 12 }}>{execution.error}</div> : null}<InspectorBlock title="解析配置" value={execution.resolved_config} /><InspectorBlock title="步骤输出" value={execution.output} /></> : <p className="muted" style={{ marginTop: 16, fontSize: 13 }}>选择一个步骤查看详情</p>}</aside> }
function SmallMetric({ label, value }: { label: string; value: string }) { return <div><div className="muted" style={{ fontSize: 11 }}>{label}</div><div className="tabular-nums" style={{ marginTop: 4, fontSize: 13, fontWeight: 600, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{value}</div></div> }
function InspectorBlock({ title, value }: { title: string; value: unknown }) { return <div style={{ marginTop: 18 }}><h3 style={{ margin: '0 0 8px', fontSize: 12 }}>{title}</h3><pre className="surface-raised font-mono" style={{ margin: 0, maxHeight: 180, overflow: 'auto', borderRadius: 10, padding: 12, whiteSpace: 'pre-wrap', color: 'var(--text-secondary)', fontSize: 11 }}>{jsonText(value)}</pre></div> }
function TabButton({ active, onClick, children }: { active: boolean; onClick: () => void; children: React.ReactNode }) { return <button type="button" onClick={onClick} style={{ border: 0, borderBottom: active ? '2px solid var(--accent)' : '2px solid transparent', background: 'transparent', padding: '8px 12px', color: active ? 'var(--text)' : 'var(--text-muted)', fontSize: 12, fontWeight: active ? 650 : 500 }}>{children}</button> }
function EventList({ events }: { events: RunDetailResponse['events'] }) { return events.length > 0 ? <div style={{ display: 'grid', gap: 4 }}>{events.map((event) => <div key={event.event_id} style={{ display: 'grid', gridTemplateColumns: '130px 1fr', gap: 14, padding: '11px 0', borderBottom: '1px solid var(--line)' }}><span className="muted tabular-nums" style={{ fontSize: 11 }}>{dateTime(event.created_at)}</span><div><div style={{ fontSize: 13, fontWeight: 600 }}>{event.event_type}</div>{event.step_id ? <span className="muted font-mono" style={{ fontSize: 10 }}>{event.step_id}</span> : null}</div></div>)}</div> : <EmptyState text="暂无审计事件" /> }
function EmptyState({ text }: { text: string }) { return <div className="surface-raised" style={{ minHeight: 100, borderRadius: 10, display: 'grid', placeItems: 'center', color: 'var(--text-muted)', fontSize: 12 }}>{text}</div> }
