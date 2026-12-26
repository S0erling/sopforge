import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { apiClient } from './api/client'
import { Sidebar, type AppRoute } from './components/Sidebar'
import { ApprovalsPage } from './pages/ApprovalsPage'
import { BlueprintsPage } from './pages/BlueprintsPage'
import { OverviewPage } from './pages/OverviewPage'
import { RunDetailPage } from './pages/RunDetailPage'
import { RunsPage } from './pages/RunsPage'
import type { AnalyticsOverviewResponse, ApprovalInboxItem, BlueprintSummary, HealthResponse, ResolveApprovalRequest, RunDetailResponse, RunSummary } from './types'

const emptyOverview: AnalyticsOverviewResponse = {
  total_runs: 0, succeeded_runs: 0, failed_runs: 0, waiting_approval_runs: 0, running_runs: 0, cancelled_runs: 0,
  success_rate: 0, pending_approvals: 0, total_cost_usd: 0, total_tokens: 0, estimated_hours_saved: 0, by_workflow: [], daily_trend: [],
}

function routeFromPath(pathname: string): { route: AppRoute; runId?: string } {
  if (pathname.startsWith('/blueprints')) return { route: 'blueprints' }
  if (pathname.startsWith('/runs/')) {
    try {
      return { route: 'runs', runId: decodeURIComponent(pathname.slice('/runs/'.length)) }
    } catch {
      return { route: 'runs' }
    }
  }
  if (pathname === '/runs') return { route: 'runs' }
  if (pathname.startsWith('/approvals')) return { route: 'approvals' }
  return { route: 'overview' }
}

function errorMessage(error: unknown, fallback: string): string {
  return error instanceof Error && error.message.length > 0 ? error.message : fallback
}

function pathForRoute(route: AppRoute): string {
  return route === 'overview' ? '/' : `/${route}`
}

function getStoredTheme(): 'light' | 'dark' {
  try {
    const stored = localStorage.getItem('sopforge-theme')
    return stored === 'dark' ? 'dark' : 'light'
  } catch {
    return 'light'
  }
}

export default function App() {
  const [location, setLocation] = useState(() => routeFromPath(window.location.pathname))
  const [theme, setTheme] = useState<'light' | 'dark'>(getStoredTheme)
  const [health, setHealth] = useState<HealthResponse | null>(null)
  const [blueprints, setBlueprints] = useState<BlueprintSummary[]>([])
  const [overview, setOverview] = useState<AnalyticsOverviewResponse>(emptyOverview)
  const [runs, setRuns] = useState<RunSummary[]>([])
  const [approvals, setApprovals] = useState<ApprovalInboxItem[]>([])
  const [runDetail, setRunDetail] = useState<RunDetailResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const runRequestSequence = useRef(0)

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    try { localStorage.setItem('sopforge-theme', theme) } catch { /* storage can be unavailable */ }
  }, [theme])

  const loadData = useCallback(async () => {
    setLoading(true)
    const [healthResult, blueprintResult, overviewResult, runsResult, approvalResult] = await Promise.allSettled([
      apiClient.getHealth(), apiClient.listBlueprints(), apiClient.getAnalyticsOverview(), apiClient.listRuns({ limit: 100 }), apiClient.listApprovals(),
    ])
    if (healthResult.status === 'fulfilled') setHealth(healthResult.value)
    if (blueprintResult.status === 'fulfilled') setBlueprints(blueprintResult.value)
    if (overviewResult.status === 'fulfilled') setOverview(overviewResult.value)
    if (runsResult.status === 'fulfilled') setRuns(runsResult.value)
    if (approvalResult.status === 'fulfilled') setApprovals(approvalResult.value)
    const failed = [healthResult, blueprintResult, overviewResult, runsResult, approvalResult].filter((result) => result.status === 'rejected')
    if (failed.length > 0) {
      const firstFailure = failed[0] as PromiseRejectedResult
      setError(errorMessage(firstFailure.reason, '暂时无法连接后端服务'))
    } else {
      setError(null)
    }
    setLoading(false)
  }, [])

  useEffect(() => { void loadData() }, [loadData])
  useEffect(() => {
    const onPopState = () => setLocation(routeFromPath(window.location.pathname))
    window.addEventListener('popstate', onPopState)
    return () => window.removeEventListener('popstate', onPopState)
  }, [])
  useEffect(() => {
    const sequence = ++runRequestSequence.current
    if (location.runId === undefined) {
      setRunDetail(null)
      return
    }
    apiClient.getRun(location.runId).then((detail) => {
      if (sequence === runRequestSequence.current) setRunDetail(detail)
    }).catch((reason: unknown) => {
      if (sequence === runRequestSequence.current) {
        setRunDetail(null)
        setError(errorMessage(reason, '无法加载运行详情'))
      }
    })
  }, [location.runId])

  const navigate = (route: AppRoute) => {
    const path = pathForRoute(route)
    window.history.pushState({}, '', path)
    setLocation({ route })
  }
  const openRun = (runId: string) => {
    window.history.pushState({}, '', `/runs/${encodeURIComponent(runId)}`)
    setLocation({ route: 'runs', runId })
  }
  const startRun = async (workflowId: string, inputs: Record<string, unknown>, useSample: boolean) => {
    try {
      const detail = await apiClient.startRun({ workflow_id: workflowId, inputs, use_sample: useSample })
      setRunDetail(detail)
      openRun(detail.run.run_id)
      await loadData()
    } catch (reason: unknown) {
      setError(errorMessage(reason, '启动运行失败'))
    }
  }
  const refreshDetail = async () => {
    if (location.runId) {
      const sequence = ++runRequestSequence.current
      try {
        const detail = await apiClient.getRun(location.runId)
        if (sequence === runRequestSequence.current) setRunDetail(detail)
      } catch (reason: unknown) {
        if (sequence === runRequestSequence.current) setError(errorMessage(reason, '刷新运行详情失败'))
      }
    }
    try {
      await loadData()
    } catch (reason: unknown) {
      setError(errorMessage(reason, '刷新数据失败'))
    }
  }
  const resume = async () => {
    if (location.runId === undefined) return
    try {
      const detail = await apiClient.resumeRun(location.runId)
      setRunDetail(detail)
      await loadData()
    } catch (reason: unknown) {
      setError(errorMessage(reason, '续跑失败'))
    }
  }
  const cancel = async () => {
    if (location.runId === undefined) return
    try {
      const detail = await apiClient.cancelRun(location.runId)
      setRunDetail(detail)
      await loadData()
    } catch (reason: unknown) {
      setError(errorMessage(reason, '取消运行失败'))
    }
  }
  const resolveApproval = async (ticketId: string, request: ResolveApprovalRequest) => {
    try {
      const detail = await apiClient.resolveApproval(ticketId, request)
      setRunDetail(detail)
      openRun(detail.run.run_id)
      await loadData()
    } catch (reason: unknown) {
      setError(errorMessage(reason, '审批提交失败'))
    }
  }

  const currentPage = useMemo(() => {
    if (location.runId && runDetail) return <RunDetailPage detail={runDetail} onBack={() => navigate('runs')} onRefresh={refreshDetail} onResume={resume} onCancel={cancel} onResolveApproval={resolveApproval} />
    if (location.route === 'blueprints') return <BlueprintsPage blueprints={blueprints} onBlueprintsChange={loadData} onStartRun={startRun} />
    if (location.route === 'runs') return <RunsPage runs={runs} blueprints={blueprints} onOpenRun={openRun} />
    if (location.route === 'approvals') return <ApprovalsPage approvals={approvals} onOpenRun={openRun} onResolve={resolveApproval} />
    return <OverviewPage overview={overview} runs={runs} blueprints={blueprints} onRunSample={(workflowId) => void startRun(workflowId, {}, true)} onOpenRun={openRun} loading={loading} />
  }, [approvals, blueprints, cancel, loadData, loading, location.route, location.runId, overview, refreshDetail, resume, runDetail, runs])

  return <div className="app-shell"><Sidebar currentRoute={location.route} pendingApprovals={health?.pending_approvals ?? approvals.filter((item) => item.status === 'pending').length} health={health} onNavigate={navigate} theme={theme} onThemeChange={setTheme} /><main className="main-shell">{error ? <div role="alert" style={{ margin: '16px 24px 0', padding: '10px 14px', borderRadius: 10, background: 'var(--danger-bg)', color: 'var(--danger-text)', fontSize: 12, display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}><span>{error}</span><button type="button" className="button button-quiet" onClick={() => setError(null)} aria-label="关闭错误提示">关闭</button></div> : null}{currentPage}</main></div>
}
