import { useMemo, useState } from 'react'
import type { DAGPlanDTO, StepExecution, StepSpec, WorkflowSpec } from '../types'

interface DagCanvasProps {
  dag: DAGPlanDTO
  workflow: WorkflowSpec
  steps?: StepExecution[]
  selectedStepId?: string | null
  onSelect?: (stepId: string) => void
  height?: number
}

interface DagNode {
  id: string
  spec?: StepSpec
  execution?: StepExecution
  x: number
  y: number
  layer: number
  index: number
}

const nodeWidth = 176
const nodeHeight = 76
const xGap = 36
const yGap = 18

function stateColor(status: StepExecution['status'] | undefined): string {
  if (status === 'succeeded') return '#36a269'
  if (status === 'failed') return '#c65161'
  if (status === 'running' || status === 'waiting_approval') return '#b67c16'
  if (status === 'cancelled' || status === 'skipped') return '#8e95a2'
  return '#a7adb7'
}

function typeLabel(type: string): string {
  const labels: Record<string, string> = {
    llm: '模型处理',
    collector: '信息采集',
    transform: '内容生成',
    quality_gate: '质量检查',
    approval: '人工审批',
  }
  return labels[type] ?? type
}

function edgePairs(dag: DAGPlanDTO): [string, string][] {
  return Object.entries(dag.edges).flatMap(([source, targets]) => targets.map((target): [string, string] => [source, target]))
}

export function DagCanvas({ dag, workflow, steps = [], selectedStepId, onSelect, height = 420 }: DagCanvasProps) {
  const [hoveredId, setHoveredId] = useState<string | null>(null)
  const [internalSelected, setInternalSelected] = useState<string | null>(null)
  const activeId = selectedStepId === undefined ? internalSelected : selectedStepId
  const stepById = useMemo(() => new Map(workflow.steps.map((step) => [step.id, step])), [workflow.steps])
  const executionById = useMemo(() => new Map(steps.map((step) => [step.step_id, step])), [steps])
  const nodes = useMemo(() => {
    const maxSize = Math.max(1, ...dag.layers.map((layer) => layer.length))
    const width = Math.max(640, maxSize * (nodeWidth + xGap) + 80)
    const result: DagNode[] = []
    dag.layers.forEach((layer, layerIndex) => {
      const totalHeight = layer.length * nodeHeight + Math.max(0, layer.length - 1) * yGap
      const top = Math.max(28, (height - totalHeight) / 2)
      layer.forEach((id, index) => {
        result.push({
          id,
          spec: stepById.get(id),
          execution: executionById.get(id),
          x: 40 + layerIndex * (nodeWidth + 70),
          y: top + index * (nodeHeight + yGap),
          layer: layerIndex,
          index,
        })
      })
    })
    return { nodes: result, width }
  }, [dag.layers, executionById, height, stepById])

  const nodeMap = new Map(nodes.nodes.map((node) => [node.id, node]))
  const pairs = edgePairs(dag)
  const related = new Set<string>()
  if (activeId) {
    related.add(activeId)
    pairs.forEach(([source, target]) => {
      if (source === activeId) related.add(target)
      if (target === activeId) related.add(source)
    })
  }

  const selectNode = (id: string) => {
    setInternalSelected(id)
    onSelect?.(id)
  }

  return (
    <div className="surface-raised" style={{ borderRadius: 12, overflow: 'auto', minHeight: height }}>
      <svg
        viewBox={`0 0 ${nodes.width} ${height}`}
        width="100%"
        height={height}
        role="img"
        aria-label="工作流步骤 DAG"
        style={{ minWidth: Math.min(nodes.width, 720), display: 'block' }}
      >
        <defs>
          <marker id="dag-arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto" markerUnits="strokeWidth">
            <path d="M0,0 L8,4 L0,8" fill="none" stroke="var(--text-muted)" strokeWidth="1.2" />
          </marker>
        </defs>
        {pairs.map(([source, target]) => {
          const from = nodeMap.get(source)
          const to = nodeMap.get(target)
          if (from === undefined || to === undefined) return null
          const edgeActive = activeId === source || activeId === target || (related.has(source) && related.has(target))
          const x1 = from.x + nodeWidth
          const y1 = from.y + nodeHeight / 2
          const x2 = to.x
          const y2 = to.y + nodeHeight / 2
          const bend = Math.max(28, (x2 - x1) * 0.45)
          return (
            <path
              key={`${source}-${target}`}
              className="dag-edge"
              d={`M ${x1} ${y1} C ${x1 + bend} ${y1}, ${x2 - bend} ${y2}, ${x2} ${y2}`}
              fill="none"
              stroke={edgeActive ? 'var(--accent)' : 'var(--line)'}
              strokeWidth={edgeActive ? 2 : 1.4}
              opacity={activeId && edgeActive === false ? 0.35 : 1}
              markerEnd="url(#dag-arrow)"
            />
          )
        })}
        {nodes.nodes.map((node) => {
          const status = node.execution?.status
          const selected = activeId === node.id
          const dimmed = activeId === null ? false : activeId === node.id ? false : related.has(node.id) === false
          const title = node.spec?.name ?? node.id
          return (
            <g
              key={node.id}
              role="button"
              tabIndex={0}
              aria-label={`${title}，${typeLabel(node.spec?.type ?? 'step')}`}
              onClick={() => selectNode(node.id)}
              onKeyDown={(event) => {
                if (event.key === 'Enter' || event.key === ' ') selectNode(node.id)
              }}
              onMouseEnter={() => setHoveredId(node.id)}
              onMouseLeave={() => setHoveredId(null)}
              style={{ cursor: 'pointer', opacity: dimmed ? 0.42 : 1 }}
            >
              <rect
                className={`dag-node ${selected ? 'dag-node-selected' : ''}`}
                x={node.x}
                y={node.y}
                width={nodeWidth}
                height={nodeHeight}
                rx="10"
                fill="var(--surface)"
                stroke={selected || hoveredId === node.id ? 'var(--accent)' : 'var(--line)'}
                strokeWidth={selected ? 2 : 1}
              />
              <circle cx={node.x + 16} cy={node.y + 19} r="4" fill={stateColor(status)} />
              <text x={node.x + 28} y={node.y + 23} fill="var(--text)" fontSize="12" fontWeight="600">
                {title.length > 19 ? `${title.slice(0, 18)}…` : title}
              </text>
              <text x={node.x + 12} y={node.y + 44} fill="var(--text-muted)" fontSize="10">
                {typeLabel(node.spec?.type ?? 'step')}
              </text>
              <text x={node.x + 12} y={node.y + 62} fill="var(--text-secondary)" fontSize="10" style={{ fontVariantNumeric: 'tabular-nums' }}>
                {status ? statusLabel(status) : '待执行'}
              </text>
              {node.execution && (node.execution.cost_usd > 0 || node.execution.attempt > 0) ? (
                <text x={node.x + nodeWidth - 12} y={node.y + 62} textAnchor="end" fill="var(--text-muted)" fontSize="10" style={{ fontVariantNumeric: 'tabular-nums' }}>
                  {node.execution.cost_usd > 0 ? `$${node.execution.cost_usd.toFixed(2)}` : `${node.execution.attempt} 次`}
                </text>
              ) : null}
            </g>
          )
        })}
      </svg>
    </div>
  )
}

function statusLabel(status: StepExecution['status']): string {
  const labels: Record<StepExecution['status'], string> = {
    pending: '待开始', running: '运行中', waiting_approval: '待审批', succeeded: '已完成', failed: '失败', skipped: '已跳过', cancelled: '已取消',
  }
  return labels[status]
}
