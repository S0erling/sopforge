import { BarChart3, ClipboardCheck, LayoutDashboard, Moon, Network, PanelLeft, Sun, Workflow } from 'lucide-react'
import type { HealthResponse } from '../types'

export type AppRoute = 'overview' | 'blueprints' | 'runs' | 'approvals'

interface SidebarProps {
  currentRoute: AppRoute
  pendingApprovals: number
  health?: HealthResponse | null
  onNavigate: (route: AppRoute) => void
  theme: 'light' | 'dark'
  onThemeChange: (theme: 'light' | 'dark') => void
}

const items: { route: AppRoute; label: string; icon: typeof LayoutDashboard }[] = [
  { route: 'overview', label: '总览', icon: LayoutDashboard },
  { route: 'blueprints', label: '商业蓝图', icon: Network },
  { route: 'runs', label: '运行记录', icon: BarChart3 },
  { route: 'approvals', label: '审批队列', icon: ClipboardCheck },
]

export function Sidebar({ currentRoute, pendingApprovals, health, onNavigate, theme, onThemeChange }: SidebarProps) {
  return (
    <aside className="sidebar" aria-label="主导航">
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '0 8px' }}>
        <div style={{ width: 32, height: 32, borderRadius: 10, background: 'var(--accent)', display: 'grid', placeItems: 'center', color: 'white' }}>
          <Workflow size={18} strokeWidth={1.5} />
        </div>
        <div>
          <div style={{ fontSize: 15, fontWeight: 700, letterSpacing: '-0.02em' }}>SOPForge</div>
          <div className="muted" style={{ fontSize: 11 }}>运营工作台</div>
        </div>
      </div>

      <nav aria-label="工作台导航">
        {items.map(({ route, label, icon: Icon }) => (
          <button
            key={route}
            type="button"
            className={`nav-link ${currentRoute === route ? 'active' : ''}`}
            onClick={() => onNavigate(route)}
            aria-current={currentRoute === route ? 'page' : undefined}
          >
            <Icon size={17} strokeWidth={1.5} />
            <span>{label}</span>
            {route === 'approvals' && pendingApprovals > 0 ? <span className="nav-count tabular-nums">{pendingApprovals}</span> : null}
          </button>
        ))}
      </nav>

      <div style={{ marginTop: 'auto', display: 'grid', gap: 12 }}>
        <div className="surface-raised" style={{ padding: 12, borderRadius: 10 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
            <span style={{ width: 7, height: 7, borderRadius: '50%', background: health?.status === 'ok' ? '#36a269' : 'var(--text-muted)' }} />
            <span style={{ fontSize: 12, color: 'var(--text-secondary)' }}>后端服务</span>
            <span className="tabular-nums muted" style={{ marginLeft: 'auto', fontSize: 11 }}>{health?.status === 'ok' ? '正常' : '未连接'}</span>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <span style={{ width: 7, height: 7, borderRadius: '50%', background: health?.llm_provider ? 'var(--accent)' : 'var(--text-muted)' }} />
            <span style={{ fontSize: 12, color: 'var(--text-secondary)' }}>LLM Provider</span>
            <span className="font-mono muted" style={{ marginLeft: 'auto', fontSize: 10 }}>{health?.llm_provider ?? '—'}</span>
          </div>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '0 8px' }}>
          <span className="muted" style={{ fontSize: 11 }}>显示模式</span>
          <button
            type="button"
            className="icon-button"
            onClick={() => onThemeChange(theme === 'light' ? 'dark' : 'light')}
            aria-label={theme === 'light' ? '切换深色模式' : '切换浅色模式'}
            title={theme === 'light' ? '切换深色模式' : '切换浅色模式'}
          >
            {theme === 'light' ? <Moon size={17} strokeWidth={1.5} /> : <Sun size={17} strokeWidth={1.5} />}
          </button>
        </div>
        <div className="muted" style={{ display: 'flex', alignItems: 'center', gap: 6, padding: '0 8px', fontSize: 11 }}>
          <PanelLeft size={13} strokeWidth={1.5} />
          <span className="font-mono">v0.4</span>
        </div>
      </div>
    </aside>
  )
}
