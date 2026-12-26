export type JsonValue = string | number | boolean | null | JsonValue[] | { [key: string]: JsonValue }
export type JsonObject = { [key: string]: JsonValue }

export type RunStatus = 'pending' | 'running' | 'waiting_approval' | 'succeeded' | 'failed' | 'cancelled'
export type StepStatus = 'pending' | 'running' | 'waiting_approval' | 'succeeded' | 'failed' | 'skipped' | 'cancelled'
export type ApprovalStatus = 'pending' | 'approved' | 'rejected'

export interface RetryPolicy {
  max_attempts: number
  backoff_seconds: number
  backoff_multiplier: number
}

export interface InputFieldSpec {
  name?: string | null
  type: string
  required: boolean
  default?: unknown
  description?: string | null
}

export interface StepSpec {
  id: string
  name: string
  type: string
  depends_on: string[]
  config: JsonObject
  retry: RetryPolicy
  timeout_seconds?: number | null
  idempotent: boolean
  condition?: string | boolean | null
  description?: string | null
}

export interface WorkflowSpec {
  id: string
  name: string
  version: string
  category?: string | null
  monetization_model?: string | null
  estimated_manual_minutes?: number | null
  description?: string | null
  budget_usd?: number | null
  inputs_schema: Record<string, InputFieldSpec>
  steps: StepSpec[]
  tags: string[]
}

export interface DAGPlanDTO {
  topological_order: string[]
  layers: string[][]
  edges: Record<string, string[]>
}

export interface HealthResponse {
  status: 'ok'
  version: string
  llm_provider: string
  workflow_count: number
  pending_approvals: number
}

export interface BlueprintSummary {
  id: string
  name: string
  version: string
  category?: string | null
  description?: string | null
  monetization_model?: string | null
  estimated_manual_minutes?: number | null
  budget_usd?: number | null
  inputs_schema: Record<string, InputFieldSpec>
  tags: string[]
  step_count: number
  is_builtin: boolean
  dag: DAGPlanDTO
  sample_inputs: Record<string, unknown>
}

export interface BlueprintDetail extends BlueprintSummary {
  spec: WorkflowSpec
  raw_yaml: string
}

export interface ValidateYamlResponse {
  valid: boolean
  workflow?: WorkflowSpec | null
  dag?: DAGPlanDTO | null
  error?: string | null
}

export interface StepCountSummary {
  total: number
  pending: number
  running: number
  waiting_approval: number
  succeeded: number
  failed: number
  skipped: number
  cancelled: number
}

export interface RunSummary {
  run_id: string
  workflow_id: string
  workflow_name: string
  workflow_category?: string | null
  estimated_manual_minutes?: number | null
  status: RunStatus
  total_cost_usd: number
  total_tokens: number
  budget_usd: number
  step_counts: StepCountSummary
  pending_approvals_count: number
  artifact_count: number
  error?: string | null
  reviewer_comment?: string | null
  created_at: string
  updated_at: string
}

export interface ArtifactMeta {
  artifact_id: string
  run_id: string
  step_id: string
  name: string
  mime_type: string
  metadata: JsonObject
  created_at: string
}

export interface ArtifactDetail extends ArtifactMeta {
  content: unknown
}

export interface ApprovalInboxItem {
  ticket_id: string
  run_id: string
  step_id: string
  status: ApprovalStatus
  prompt: string
  payload: unknown
  decision?: string | null
  reviewer_comment?: string | null
  created_at: string
  resolved_at?: string | null
  workflow_id: string
  workflow_name: string
  step_name: string
  allow_edit: boolean
  checklist: string[]
}

export interface StepExecution {
  run_id: string
  step_id: string
  status: StepStatus
  attempt: number
  idempotency_key?: string | null
  resolved_config: JsonObject
  input: JsonObject
  output: unknown
  error?: string | null
  tokens_used: number
  cost_usd: number
  started_at?: string | null
  finished_at?: string | null
  reviewer_comment?: string | null
}

export interface AuditEvent {
  event_id: string
  run_id: string
  event_type: string
  step_id?: string | null
  payload: JsonObject
  created_at: string
}

export interface RunDetailResponse {
  run: RunSummary
  inputs: Record<string, unknown>
  workflow: WorkflowSpec
  dag: DAGPlanDTO
  steps: StepExecution[]
  approvals: ApprovalInboxItem[]
  artifacts: ArtifactMeta[]
  events: AuditEvent[]
}

export interface RunMetrics {
  total_runs: number
  succeeded_runs: number
  failed_runs: number
  waiting_approval_runs: number
  running_runs: number
  cancelled_runs: number
  success_rate: number
  pending_approvals: number
  total_cost_usd: number
  total_tokens: number
  estimated_hours_saved: number
}

export interface WorkflowMetrics extends RunMetrics {
  workflow_id: string
  workflow_name: string
  workflow_category?: string | null
}

export interface DailyMetric extends RunMetrics {
  date: string
}

export interface AnalyticsOverviewResponse extends RunMetrics {
  by_workflow: WorkflowMetrics[]
  daily_trend: DailyMetric[]
}

export interface StartRunRequest {
  workflow_id: string
  inputs: Record<string, unknown>
  use_sample: boolean
}

export interface ResolveApprovalRequest {
  decision: 'approved' | 'rejected'
  comment: string
  edited_payload?: unknown
  auto_resume: boolean
}

export interface ApiErrorShape {
  detail?: string | { msg?: string }[] | unknown
}
