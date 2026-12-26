import { fireEvent, render, screen } from '@testing-library/react'
import { DagCanvas } from '../components/DagCanvas'
import type { DAGPlanDTO, WorkflowSpec } from '../types'

const workflow: WorkflowSpec = {
  id: 'demo', name: '示例流程', version: '1.0.0', category: '测试', inputs_schema: {}, tags: [],
  steps: [
    { id: 'collect', name: '采集信息', type: 'collector', depends_on: [], config: {}, retry: { max_attempts: 1, backoff_seconds: 0, backoff_multiplier: 1 }, idempotent: true },
    { id: 'draft', name: '生成草稿', type: 'llm', depends_on: ['collect'], config: {}, retry: { max_attempts: 1, backoff_seconds: 0, backoff_multiplier: 1 }, idempotent: true },
  ],
}
const dag: DAGPlanDTO = { topological_order: ['collect', 'draft'], layers: [['collect'], ['draft']], edges: { collect: ['draft'], draft: [] } }

test('renders layered DAG and highlights selected node with callback', () => {
  const onSelect = vi.fn()
  render(<DagCanvas dag={dag} workflow={workflow} onSelect={onSelect} />)
  expect(screen.getByRole('img', { name: '工作流步骤 DAG' })).toBeInTheDocument()
  expect(screen.getByRole('button', { name: /采集信息/ })).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: /生成草稿/ }))
  expect(onSelect).toHaveBeenCalledWith('draft')
})
