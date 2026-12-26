import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ApprovalDrawer } from '../components/ApprovalDrawer'
import type { ApprovalInboxItem } from '../types'

const approval = (allow_edit: boolean): ApprovalInboxItem => ({
  ticket_id: 'ticket-1', run_id: 'run-1', step_id: 'review', status: 'pending', prompt: '请核对报价范围', payload: { total: 100, currency: 'USD' }, decision: null, reviewer_comment: null,
  created_at: '2026-01-01T00:00:00Z', resolved_at: null, workflow_id: 'demo', workflow_name: '报价流程', step_name: '人工复核', allow_edit, checklist: ['确认范围', '确认金额'],
})

test('allows valid edited payload and submits it', async () => {
  const user = userEvent.setup()
  const onResolve = vi.fn().mockResolvedValue(undefined)
  render(<ApprovalDrawer approval={approval(true)} onResolve={onResolve} />)
  await user.click(screen.getByRole('button', { name: '修改后通过' }))
  const editor = screen.getByRole('textbox', { name: '编辑审批内容' })
  await user.clear(editor)
  await user.paste('{"total": 120}')
  await user.click(screen.getByRole('button', { name: '批准并继续' }))
  await waitFor(() => expect(onResolve).toHaveBeenCalledWith(expect.objectContaining({ decision: 'approved', edited_payload: { total: 120 } })))
})

test('blocks editing when allow_edit is false', async () => {
  render(<ApprovalDrawer approval={approval(false)} onResolve={vi.fn()} />)
  expect(screen.queryByRole('button', { name: '修改后通过' })).not.toBeInTheDocument()
  expect(screen.queryByRole('textbox', { name: '编辑审批内容' })).not.toBeInTheDocument()
  expect(screen.getByText(/仅支持只读查看/)).toBeInTheDocument()
})

test('shows backend rejection message instead of JSON error', async () => {
  const user = userEvent.setup()
  const onResolve = vi.fn().mockRejectedValue(new Error('审批服务拒绝了本次操作'))
  render(<ApprovalDrawer approval={approval(true)} onResolve={onResolve} />)
  await user.click(screen.getByRole('button', { name: '批准并继续' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('审批服务拒绝了本次操作')
  expect(screen.getByRole('alert')).not.toHaveTextContent('JSON 格式无效')
})

test('blocks edited null payload explicitly', async () => {
  const user = userEvent.setup()
  const onResolve = vi.fn().mockResolvedValue(undefined)
  render(<ApprovalDrawer approval={approval(true)} onResolve={onResolve} />)
  await user.click(screen.getByRole('button', { name: '修改后通过' }))
  const editor = screen.getByRole('textbox', { name: '编辑审批内容' })
  await user.clear(editor)
  await user.paste('null')
  await user.click(screen.getByRole('button', { name: '批准并继续' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('编辑后的审批内容不能为 null')
  expect(onResolve).not.toHaveBeenCalled()
})

test('rejects invalid JSON and supports rejection', async () => {
  const user = userEvent.setup()
  const onResolve = vi.fn().mockResolvedValue(undefined)
  render(<ApprovalDrawer approval={approval(true)} onResolve={onResolve} />)
  await user.click(screen.getByRole('button', { name: '修改后通过' }))
  const editor = screen.getByRole('textbox', { name: '编辑审批内容' })
  await user.clear(editor)
  await user.paste('{invalid')
  await user.click(screen.getByRole('button', { name: '批准并继续' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('JSON 格式无效')
  expect(onResolve).not.toHaveBeenCalled()
  await user.click(screen.getByRole('button', { name: '驳回' }))
  await waitFor(() => expect(onResolve).toHaveBeenCalledWith(expect.objectContaining({ decision: 'rejected' })))
})
