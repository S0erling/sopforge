import type {
  AnalyticsOverviewResponse,
  ApprovalInboxItem,
  ArtifactDetail,
  ArtifactMeta,
  BlueprintDetail,
  BlueprintSummary,
  HealthResponse,
  ResolveApprovalRequest,
  RunDetailResponse,
  RunStatus,
  RunSummary,
  StartRunRequest,
  ValidateYamlResponse,
} from '../types'
import type { ApiErrorShape } from '../types'

export class ApiClientError extends Error {
  status: number
  detail: unknown

  constructor(message: string, status: number, detail?: unknown) {
    super(message)
    this.name = 'ApiClientError'
    this.status = status
    this.detail = detail
  }
}

function extractDetail(payload: ApiErrorShape | unknown, fallback: string): string {
  if (payload instanceof Object && 'detail' in payload) {
    const detail = (payload as ApiErrorShape).detail
    if (typeof detail === 'string' && detail.length > 0) return detail
    if (Array.isArray(detail)) {
      const messages = detail.map((item) => {
        if (item instanceof Object && 'msg' in item) {
          return String((item as { msg?: unknown }).msg ?? '')
        }
        return String(item)
      }).filter(Boolean)
      if (messages.length > 0) return messages.join('，')
    }
    if (detail === undefined) return fallback
    return String(detail)
  }
  return fallback
}

export class ApiClient {
  constructor(private readonly baseUrl = '/api') {}

  private async request<T>(path: string, init: RequestInit = {}): Promise<T> {
    const headers = new Headers(init.headers)
    if (init.body && headers.has('Content-Type') === false) {
      headers.set('Content-Type', 'application/json')
    }
    const response = await fetch(`${this.baseUrl}${path}`, { ...init, headers })
    if (response.ok === false) {
      let payload: unknown
      try {
        payload = await response.json()
      } catch {
        payload = undefined
      }
      throw new ApiClientError(
        extractDetail(payload, `请求失败（${response.status}）`),
        response.status,
        payload,
      )
    }
    if (response.status === 204) return undefined as T
    return response.json() as Promise<T>
  }

  getHealth(): Promise<HealthResponse> {
    return this.request('/health')
  }

  listBlueprints(): Promise<BlueprintSummary[]> {
    return this.request('/blueprints')
  }

  getBlueprint(workflowId: string): Promise<BlueprintDetail> {
    return this.request(`/blueprints/${encodeURIComponent(workflowId)}`)
  }

  validateBlueprint(yamlContent: string): Promise<ValidateYamlResponse> {
    return this.request('/blueprints/validate', {
      method: 'POST',
      body: JSON.stringify({ yaml_content: yamlContent }),
    })
  }

  createBlueprint(yamlContent: string): Promise<BlueprintDetail> {
    return this.request('/blueprints', {
      method: 'POST',
      body: JSON.stringify({ yaml_content: yamlContent }),
    })
  }

  deleteBlueprint(workflowId: string): Promise<void> {
    return this.request(`/blueprints/${encodeURIComponent(workflowId)}`, { method: 'DELETE' })
  }

  listRuns(filters: { status?: RunStatus; workflowId?: string; limit?: number } = {}): Promise<RunSummary[]> {
    const params = new URLSearchParams()
    if (filters.status) params.set('status', filters.status)
    if (filters.workflowId) params.set('workflow_id', filters.workflowId)
    if (filters.limit === undefined) {
      // No limit parameter keeps the server default
    } else {
      params.set('limit', String(filters.limit))
    }
    const query = params.toString()
    return this.request(`/runs${query ? `?${query}` : ''}`)
  }

  startRun(request: StartRunRequest): Promise<RunDetailResponse> {
    return this.request('/runs', { method: 'POST', body: JSON.stringify(request) })
  }

  getRun(runId: string): Promise<RunDetailResponse> {
    return this.request(`/runs/${encodeURIComponent(runId)}`)
  }

  resumeRun(runId: string, extraContext?: Record<string, unknown>): Promise<RunDetailResponse> {
    return this.request(`/runs/${encodeURIComponent(runId)}/resume`, {
      method: 'POST',
      body: JSON.stringify(extraContext === undefined ? {} : { extra_context: extraContext }),
    })
  }

  cancelRun(runId: string): Promise<RunDetailResponse> {
    return this.request(`/runs/${encodeURIComponent(runId)}/cancel`, { method: 'POST' })
  }

  listRunArtifacts(runId: string): Promise<ArtifactMeta[]> {
    return this.request(`/runs/${encodeURIComponent(runId)}/artifacts`)
  }

  getArtifact(artifactId: string): Promise<ArtifactDetail> {
    return this.request(`/artifacts/${encodeURIComponent(artifactId)}`)
  }

  artifactDownloadUrl(artifactId: string): string {
    return `${this.baseUrl}/artifacts/${encodeURIComponent(artifactId)}/download`
  }

  listApprovals(filters: { status?: 'pending' | 'approved' | 'rejected'; runId?: string } = {}): Promise<ApprovalInboxItem[]> {
    const params = new URLSearchParams()
    if (filters.status) params.set('status', filters.status)
    if (filters.runId) params.set('run_id', filters.runId)
    const query = params.toString()
    return this.request(`/approvals${query ? `?${query}` : ''}`)
  }

  getApproval(ticketId: string): Promise<ApprovalInboxItem> {
    return this.request(`/approvals/${encodeURIComponent(ticketId)}`)
  }

  resolveApproval(ticketId: string, request: ResolveApprovalRequest): Promise<RunDetailResponse> {
    return this.request(`/approvals/${encodeURIComponent(ticketId)}/resolve`, {
      method: 'POST',
      body: JSON.stringify(request),
    })
  }

  getAnalyticsOverview(): Promise<AnalyticsOverviewResponse> {
    return this.request('/analytics/overview')
  }
}

export const apiClient = new ApiClient()
export const api = apiClient
