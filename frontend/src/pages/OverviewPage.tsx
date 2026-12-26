import { ArrowRight, Clock3, Coins, ExternalLink, Play, RotateCcw } from 'lucide-react'
import type { AnalyticsOverviewResponse, BlueprintSummary, RunSummary } from '../types'
import { StatusBadge } from '../components/StatusBadge'
import { CostTrendChart } from '../components/CostTrendChart'

interface OverviewPageProps {
  overview?: AnalyticsOverviewResponse | null
  runs?: RunSummary[]
  blueprints?: BlueprintSummary[]
  onRunSample?: (workflowId: string) => void
  onOpenRun?: (runId: string) => void
  loading?: boolean
}

const emptyMetrics: AnalyticsOverviewResponse = {
  total_runs: 0, succeeded_runs: 0, failed_runs: 0, waiting_approval_runs: 0, running_runs: 0, cancelled_runs: 0,
  success_rate: 0, pending_approvals: 0, total_cost_usd: 0, total_tokens: 0, estimated_hours_saved: 0, by_workflow: [], daily_trend: [],
}

function formatTime(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

export function OverviewPage({ overview = emptyMetrics, runs = [], blueprints = [], onRunSample, onOpenRun, loading = false }: OverviewPageProps) {
  const metrics = overview ?? emptyMetrics
  const builtins = blueprints.filter((blueprint) => blueprint.is_builtin).slice(0, 3)
  const recentRuns = runs.slice(0, 6)
  return (
    <div className="page-wrap">
      <header style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 16, marginBottom: 24 }}>
        <div><p className="muted" style={{ margin: '0 0 6px', fontSize: 12 }}>运营工作台</p><h1 style={{ margin: 0, fontSize: 26, lineHeight: 1.2, letterSpacing: '-0.03em' }}>总览</h1><p className="secondary" style={{ margin: '8px 0 0', fontSize: 13 }}>查看运行质量、产物交付与人工节省</p></div>
        <button type="button" className="button button-secondary" onClick={() => window.location.reload()}><RotateCcw size={15} strokeWidth={1.5} />刷新数据</button>
      </header>

      <section className="kpi-grid" aria-label="核心指标">
        <KpiCard label="总运行数" value={metrics.total_runs.toLocaleString('zh-CN')} detail={`成功率 ${(metrics.success_rate * 100).toFixed(1)}%`} icon={<Play size={16} strokeWidth={1.5} />} />
        <KpiCard label="待审批任务" value={metrics.pending_approvals.toLocaleString('zh-CN')} detail={`${metrics.waiting_approval_runs} 个运行等待处理`} icon={<Clock3 size={16} strokeWidth={1.5} />} tone={metrics.pending_approvals > 0 ? 'warning' : undefined} />
        <KpiCard label="累计节省工时" value={`${metrics.estimated_hours_saved.toFixed(1)} h`} detail={`${metrics.succeeded_runs} 个成功运行`} icon={<Clock3 size={16} strokeWidth={1.5} />} />
        <KpiCard label="累计执行成本" value={`$${metrics.total_cost_usd.toFixed(2)}`} detail={`Token ${metrics.total_tokens.toLocaleString('zh-CN')}`} icon={<Coins size={16} strokeWidth={1.5} />} />
      </section>

      <div style={{ display: 'grid', gap: 16, marginTop: 16 }}>
        <CostTrendChart data={metrics.daily_trend} />
        <section className="split-grid">
          <section className="card" style={{ padding: 20 }}>
            <SectionTitle title="蓝图 ROI" caption="按成功运行的手工时长估算" />
            {metrics.by_workflow.length > 0 ? <div className="table-wrap"><table><thead><tr><th>蓝图</th><th>运行数</th><th>节省工时</th><th>成本</th></tr></thead><tbody>{metrics.by_workflow.map((item) => <tr key={item.workflow_id}><td><div style={{ color: 'var(--text)', fontWeight: 600 }}>{item.workflow_name}</div><div className="muted" style={{ fontSize: 11 }}>{item.workflow_category ?? '未分类'}</div></td><td className="tabular-nums">{item.total_runs}</td><td className="tabular-nums">{item.estimated_hours_saved.toFixed(1)} h</td><td className="tabular-nums">${item.total_cost_usd.toFixed(2)}</td></tr>)}</tbody></table></div> : <Empty text="暂无蓝图运行数据" />}
          </section>
          <section className="card" style={{ padding: 20 }}>
            <SectionTitle title="最近运行" caption="最新的运行状态" />
            {recentRuns.length > 0 ? <div style={{ display: 'grid', gap: 4 }}>{recentRuns.map((run) => <button key={run.run_id} type="button" onClick={() => onOpenRun?.(run.run_id)} style={{ border: 0, background: 'transparent', color: 'inherit', textAlign: 'left', display: 'flex', alignItems: 'center', gap: 10, padding: '10px 0', borderBottom: '1px solid var(--line)' }}><div style={{ width: 30, height: 30, display: 'grid', placeItems: 'center', borderRadius: 8, background: 'var(--surface-raised)', flexShrink: 0 }}><Play size={14} strokeWidth={1.5} /></div><div style={{ minWidth: 0, flex: 1 }}><div style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', fontSize: 13, fontWeight: 600 }}>{run.workflow_name}</div><div className="muted tabular-nums" style={{ fontSize: 11 }}>{formatTime(run.created_at)}</div></div><StatusBadge status={run.status} /></button>)}</div> : <Empty text="暂无运行记录" />}
          </section>
        </section>

        <section>
          <SectionTitle title="内置蓝图" caption="选择一套样例输入，直接开始一次试跑" />
          <div className="blueprint-grid">{builtins.map((blueprint) => <article className="card" key={blueprint.id} style={{ padding: 20 }}><div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}><span className="status-badge neutral">{blueprint.category ?? '业务流程'}</span><span className="muted font-mono" style={{ fontSize: 10 }}>v{blueprint.version}</span></div><h3 style={{ margin: '16px 0 6px', fontSize: 15 }}>{blueprint.name}</h3><p className="secondary" style={{ margin: 0, minHeight: 42, fontSize: 12, lineHeight: 1.6 }}>{blueprint.description ?? '按预设步骤运行一套完整流程'}</p><div style={{ display: 'flex', gap: 16, marginTop: 18, paddingTop: 14, borderTop: '1px solid var(--line)' }}><Metric label="人工耗时" value={`${blueprint.estimated_manual_minutes ?? 0} 分钟`} /><Metric label="步骤" value={String(blueprint.step_count)} /></div><button type="button" className="button button-primary" style={{ width: '100%', marginTop: 16 }} onClick={() => onRunSample?.(blueprint.id)}><Play size={15} strokeWidth={1.5} />示例试跑</button></article>)}</div>
          {builtins.length === 0 && loading === false ? <Empty text="暂无内置蓝图" /> : null}
        </section>
      </div>
    </div>
  )
}

function KpiCard({ label, value, detail, icon, tone }: { label: string; value: string; detail: string; icon: React.ReactNode; tone?: 'warning' }) {
  return <article className="card" style={{ padding: 20 }}><div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}><span className="muted" style={{ fontSize: 12 }}>{label}</span><span style={{ color: tone === 'warning' ? 'var(--warning-text)' : 'var(--text-muted)' }}>{icon}</span></div><div className="tabular-nums" style={{ marginTop: 16, fontSize: 30, lineHeight: 1, fontWeight: 650, letterSpacing: '-0.04em' }}>{value}</div><div className="secondary tabular-nums" style={{ marginTop: 10, fontSize: 11 }}>{detail}</div></article>
}
function SectionTitle({ title, caption }: { title: string; caption: string }) { return <div style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', gap: 12, marginBottom: 14 }}><div><h2 style={{ margin: 0, fontSize: 15 }}>{title}</h2><p className="muted" style={{ margin: '4px 0 0', fontSize: 12 }}>{caption}</p></div><ExternalLink size={15} strokeWidth={1.5} color="var(--text-muted)" /></div> }
function Metric({ label, value }: { label: string; value: string }) { return <div><div className="muted" style={{ fontSize: 11 }}>{label}</div><div className="tabular-nums" style={{ marginTop: 3, fontSize: 13, fontWeight: 600 }}>{value}</div></div> }
function Empty({ text }: { text: string }) { return <div className="surface-raised" style={{ minHeight: 96, borderRadius: 10, display: 'grid', placeItems: 'center', color: 'var(--text-muted)', fontSize: 12 }}>{text}<ArrowRight size={14} strokeWidth={1.5} /></div> }
