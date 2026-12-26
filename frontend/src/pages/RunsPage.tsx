import { Search } from 'lucide-react'
import { useMemo, useState } from 'react'
import type { BlueprintSummary, RunStatus, RunSummary } from '../types'
import { StatusBadge } from '../components/StatusBadge'

interface RunsPageProps {
  runs: RunSummary[]
  blueprints: BlueprintSummary[]
  onOpenRun: (runId: string) => void
}

function formatDate(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

export function RunsPage({ runs, blueprints, onOpenRun }: RunsPageProps) {
  const [status, setStatus] = useState<RunStatus | 'all'>('all')
  const [workflowId, setWorkflowId] = useState('all')
  const [query, setQuery] = useState('')
  const filtered = useMemo(() => runs.filter((run) => (status === 'all' || run.status === status) && (workflowId === 'all' || run.workflow_id === workflowId) && (query.length === 0 || run.workflow_name.toLowerCase().includes(query.toLowerCase()) || run.run_id.includes(query))), [query, runs, status, workflowId])
  return <div className="page-wrap"><header style={{ marginBottom: 24 }}><p className="muted" style={{ margin: '0 0 6px', fontSize: 12 }}>执行记录</p><h1 style={{ margin: 0, fontSize: 26, letterSpacing: '-0.03em' }}>运行记录</h1><p className="secondary" style={{ margin: '8px 0 0', fontSize: 13 }}>查看每一次流程运行的状态、成本和产物数量</p></header><section className="card" style={{ padding: 20 }}><div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 16 }}><label style={{ position: 'relative', flex: '1 1 220px' }}><Search size={15} strokeWidth={1.5} style={{ position: 'absolute', left: 11, top: 11, color: 'var(--text-muted)' }} /><input className="input" style={{ paddingLeft: 32 }} value={query} onChange={(event) => setQuery(event.target.value)} placeholder="搜索蓝图或运行 ID" aria-label="搜索运行记录" /></label><select className="select" style={{ width: 160 }} value={status} onChange={(event) => setStatus(event.target.value as RunStatus | 'all')} aria-label="按状态筛选"><option value="all">全部状态</option><option value="pending">待开始</option><option value="running">运行中</option><option value="waiting_approval">待审批</option><option value="succeeded">已完成</option><option value="failed">失败</option><option value="cancelled">已取消</option></select><select className="select" style={{ width: 190 }} value={workflowId} onChange={(event) => setWorkflowId(event.target.value)} aria-label="按蓝图筛选"><option value="all">全部蓝图</option>{blueprints.map((blueprint) => <option key={blueprint.id} value={blueprint.id}>{blueprint.name}</option>)}</select></div><div className="table-wrap"><table><thead><tr><th>蓝图</th><th>状态</th><th>步骤</th><th>成本</th><th>产物</th><th>创建时间</th><th /></tr></thead><tbody>{filtered.map((run) => <tr key={run.run_id}><td><div style={{ color: 'var(--text)', fontWeight: 600 }}>{run.workflow_name}</div><div className="muted font-mono" style={{ marginTop: 3, fontSize: 10 }}>{run.run_id}</div></td><td><StatusBadge status={run.status} /></td><td className="tabular-nums">{run.step_counts.succeeded}/{run.step_counts.total}</td><td className="tabular-nums">${run.total_cost_usd.toFixed(2)}</td><td className="tabular-nums">{run.artifact_count}</td><td className="tabular-nums">{formatDate(run.created_at)}</td><td><button type="button" className="button button-quiet" onClick={() => onOpenRun(run.run_id)}>查看</button></td></tr>)}</tbody></table>{filtered.length === 0 ? <div className="surface-raised" style={{ marginTop: 12, borderRadius: 10, minHeight: 120, display: 'grid', placeItems: 'center', color: 'var(--text-muted)', fontSize: 13 }}>没有匹配的运行记录</div> : null}</div></section></div>
}
