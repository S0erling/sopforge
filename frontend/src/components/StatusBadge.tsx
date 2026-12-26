import { Check, CircleAlert, Clock3, Minus, Play, X } from 'lucide-react'
import type { ApprovalStatus, RunStatus, StepStatus } from '../types'

type StatusValue = RunStatus | StepStatus | ApprovalStatus

const labels: Record<StatusValue, string> = {
  pending: '待开始',
  running: '运行中',
  waiting_approval: '待审批',
  succeeded: '已完成',
  failed: '失败',
  skipped: '已跳过',
  cancelled: '已取消',
  approved: '已通过',
  rejected: '已驳回',
}

const tones: Record<StatusValue, 'success' | 'warning' | 'danger' | 'neutral'> = {
  pending: 'neutral',
  running: 'warning',
  waiting_approval: 'warning',
  succeeded: 'success',
  failed: 'danger',
  skipped: 'neutral',
  cancelled: 'neutral',
  approved: 'success',
  rejected: 'danger',
}

function Icon({ status }: { status: StatusValue }) {
  const IconComponent = status === 'succeeded' || status === 'approved'
    ? Check
    : status === 'failed' || status === 'rejected'
      ? X
      : status === 'running'
        ? Play
        : status === 'waiting_approval'
          ? CircleAlert
          : status === 'pending'
            ? Clock3
            : Minus
  return <IconComponent size={13} strokeWidth={1.5} aria-hidden="true" />
}

export function StatusBadge({ status, label }: { status: StatusValue; label?: string }) {
  return (
    <span className={`status-badge ${tones[status]}`} data-status={status}>
      <Icon status={status} />
      <span>{label ?? labels[status]}</span>
    </span>
  )
}

export { labels as statusLabels }
