import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ArtifactPreview } from '../components/ArtifactPreview'
import type { ArtifactDetail } from '../types'

const artifact = (name: string, mime_type: string, content: unknown): ArtifactDetail => ({ artifact_id: 'artifact-1', run_id: 'run-1', step_id: 'export', name, mime_type, metadata: {}, created_at: '2026-01-01T00:00:00Z', content })

test('uses strict sandbox for HTML preview and correct download link', () => {
  render(<ArtifactPreview artifact={artifact('share-card.html', 'text/html', '<h1>报告</h1>')} />)
  const iframe = screen.getByTitle('share-card.html 预览')
  expect(iframe).toHaveAttribute('sandbox', '')
  expect(screen.getByRole('link', { name: /下载/ })).toHaveAttribute('href', '/api/artifacts/artifact-1/download')
})

test('formats JSON and copies content', async () => {
  const user = userEvent.setup()
  const writeText = vi.fn().mockResolvedValue(undefined)
  Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText } })
  render(<ArtifactPreview artifact={artifact('result.json', 'application/json', { value: 42 })} />)
  expect(screen.getByText(/"value": 42/)).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: /复制/ }))
  expect(writeText).toHaveBeenCalledWith(expect.stringContaining('42'))
})
