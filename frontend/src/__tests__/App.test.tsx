import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { vi } from 'vitest'
import App from '../App'
import { apiClient } from '../api/client'
import type { BlueprintDetail, BlueprintSummary, HealthResponse, RunDetailResponse } from '../types'

const blueprint: BlueprintSummary = { id: 'demo', name: '示例蓝图', version: '1.0.0', category: '内容', description: '测试蓝图', monetization_model: '服务费', estimated_manual_minutes: 60, budget_usd: 5, inputs_schema: {}, tags: [], step_count: 2, is_builtin: true, dag: { topological_order: ['a', 'b'], layers: [['a'], ['b']], edges: { a: ['b'], b: [] } }, sample_inputs: { topic: '产品发布' } }
const health: HealthResponse = { status: 'ok', version: '0.4.0', llm_provider: 'mock', workflow_count: 1, pending_approvals: 1 }
const overview = { total_runs: 3, succeeded_runs: 2, failed_runs: 0, waiting_approval_runs: 1, running_runs: 0, cancelled_runs: 0, success_rate: 2 / 3, pending_approvals: 1, total_cost_usd: 1.25, total_tokens: 3200, estimated_hours_saved: 2, by_workflow: [], daily_trend: [] }

function runDetail(runId: string, workflowName: string): RunDetailResponse {
  return {
    run: { run_id: runId, workflow_id: 'demo', workflow_name: workflowName, status: 'succeeded', total_cost_usd: 0.1, total_tokens: 10, budget_usd: 5, step_counts: { total: 0, pending: 0, running: 0, waiting_approval: 0, succeeded: 0, failed: 0, skipped: 0, cancelled: 0 }, pending_approvals_count: 0, artifact_count: 0, created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:00:00Z' },
    inputs: {},
    workflow: { id: 'demo', name: workflowName, version: '1.0.0', inputs_schema: {}, steps: [], tags: [] },
    dag: { topological_order: [], layers: [], edges: {} },
    steps: [],
    approvals: [],
    artifacts: [],
    events: [],
  }
}

const blueprintDetail = { ...blueprint, spec: { id: 'demo', name: '示例蓝图', version: '1.0.0', inputs_schema: {}, steps: [], tags: [] }, raw_yaml: '' } as BlueprintDetail

beforeEach(() => {
  window.history.pushState({}, '', '/')
  vi.spyOn(apiClient, 'getHealth').mockResolvedValue(health)
  vi.spyOn(apiClient, 'listBlueprints').mockResolvedValue([blueprint])
  vi.spyOn(apiClient, 'getAnalyticsOverview').mockResolvedValue(overview)
  vi.spyOn(apiClient, 'listRuns').mockResolvedValue([])
  vi.spyOn(apiClient, 'listApprovals').mockResolvedValue([])
})
afterEach(() => vi.restoreAllMocks())

test('loads overview KPIs with tabular numbers', async () => {
  render(<App />)
  expect(await screen.findByText('总运行数')).toBeInTheDocument()
  expect(screen.getByText('3')).toHaveClass('tabular-nums')
})

test('supports navigation to blueprint page and sample run entry', async () => {
  const user = userEvent.setup()
  const startRun = vi.spyOn(apiClient, 'startRun').mockImplementation(() => new Promise(() => undefined) as never)
  render(<App />)
  await user.click(await screen.findByRole('button', { name: /商业蓝图/ }))
  expect((await screen.findAllByText('示例蓝图')).length).toBeGreaterThan(0)
  await user.click(screen.getByRole('button', { name: '总览' }))
  await user.click(await screen.findByRole('button', { name: '示例试跑' }))
  await waitFor(() => expect(startRun).toHaveBeenCalledWith(expect.objectContaining({ workflow_id: 'demo', use_sample: true })))
})

test('falls back to runs view for malformed encoded run path', async () => {
  window.history.pushState({}, '', '/runs/%E0%A4%A')
  const getRun = vi.spyOn(apiClient, 'getRun')
  render(<App />)
  expect(await screen.findByRole('button', { name: '运行记录' })).toHaveAttribute('aria-current', 'page')
  expect(getRun).not.toHaveBeenCalled()
})

test('selects the first blueprint after an asynchronous blueprint load', async () => {
  window.history.pushState({}, '', '/blueprints')
  let resolveBlueprints!: (value: BlueprintSummary[]) => void
  vi.spyOn(apiClient, 'getBlueprint').mockResolvedValue(blueprintDetail)
  vi.spyOn(apiClient, 'listBlueprints').mockImplementation(() => new Promise((resolve) => { resolveBlueprints = resolve }))
  render(<App />)
  expect(screen.getByText('请选择一套蓝图')).toBeInTheDocument()
  resolveBlueprints([blueprint])
  expect(await screen.findByText('查看步骤图和运行输入')).toBeInTheDocument()
  expect(screen.getAllByRole('heading', { name: '示例蓝图' }).length).toBeGreaterThan(0)
})

test('keeps the latest run detail when an older response resolves later', async () => {
  window.history.pushState({}, '', '/runs/run-old')
  const pending = new Map<string, (value: RunDetailResponse) => void>()
  vi.spyOn(apiClient, 'getRun').mockImplementation((runId) => new Promise((resolve) => { pending.set(runId, resolve) }))
  render(<App />)
  await waitFor(() => expect(apiClient.getRun).toHaveBeenCalledWith('run-old'))
  await act(async () => {
    window.history.pushState({}, '', '/runs/run-new')
    window.dispatchEvent(new PopStateEvent('popstate'))
  })
  await waitFor(() => expect(apiClient.getRun).toHaveBeenCalledWith('run-new'))
  await act(async () => {
    pending.get('run-new')?.(runDetail('run-new', '新运行'))
  })
  expect(await screen.findByRole('heading', { name: '新运行' })).toBeInTheDocument()
  await act(async () => {
    pending.get('run-old')?.(runDetail('run-old', '旧运行'))
  })
  await waitFor(() => expect(screen.queryByRole('heading', { name: '旧运行' })).not.toBeInTheDocument())
  expect(screen.getByRole('heading', { name: '新运行' })).toBeInTheDocument()
})

test('shows backend errors from failed operations in the top alert', async () => {
  const user = userEvent.setup()
  vi.spyOn(apiClient, 'startRun').mockRejectedValue(new Error('后端拒绝启动运行'))
  render(<App />)
  await user.click(await screen.findByRole('button', { name: '示例试跑' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('后端拒绝启动运行')
})

test('has no decorative emoji or exclamation marks in rendered UI', async () => {
  const { container } = render(<App />)
  await screen.findByText('总运行数')
  const text = container.textContent ?? ''
  expect(text).not.toMatch(new RegExp(`[${String.fromCharCode(33, 65281)}]`))
  expect(text).not.toMatch(/[\u{1F300}-\u{1FAFF}]/u)
})
