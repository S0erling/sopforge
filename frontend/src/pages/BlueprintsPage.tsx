import { Code2, Plus, RefreshCw, Save, Trash2, X } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { apiClient } from '../api/client'
import { DagCanvas } from '../components/DagCanvas'
import type { BlueprintDetail, BlueprintSummary, ValidateYamlResponse } from '../types'

interface BlueprintsPageProps {
  blueprints: BlueprintSummary[]
  onBlueprintsChange?: () => void
  onStartRun: (workflowId: string, inputs: Record<string, unknown>, useSample: boolean) => Promise<void> | void
}

const starterYaml = `id: custom-sop
name: 自定义业务流程
version: 1.0.0
category: 自定义
inputs_schema:
  topic:
    type: string
    required: true
steps:
  - id: draft
    name: 内容草稿
    type: llm
    config:
      task_kind: general
`

export function BlueprintsPage({ blueprints, onBlueprintsChange, onStartRun }: BlueprintsPageProps) {
  const [selectedId, setSelectedId] = useState<string | null>(blueprints[0]?.id ?? null)
  const [detail, setDetail] = useState<BlueprintDetail | null>(null)
  const [inputs, setInputs] = useState<Record<string, unknown>>({})
  const [loadingDetail, setLoadingDetail] = useState(false)
  const [editorOpen, setEditorOpen] = useState(false)
  const [yaml, setYaml] = useState(starterYaml)
  const [validation, setValidation] = useState<ValidateYamlResponse | null>(null)
  const [saving, setSaving] = useState(false)
  const [editorError, setEditorError] = useState<string | null>(null)
  const [pageError, setPageError] = useState<string | null>(null)

  useEffect(() => {
    if (blueprints.length === 0) {
      setSelectedId(null)
      setDetail(null)
      return
    }
    if (blueprints.some((item) => item.id === selectedId) === false) {
      setSelectedId(blueprints[0].id)
    }
  }, [blueprints, selectedId])

  useEffect(() => {
    if (selectedId === null) {
      setDetail(null)
      return
    }
    let alive = true
    setLoadingDetail(true)
    apiClient.getBlueprint(selectedId).then((next) => {
      if (alive) {
        setDetail(next)
        setInputs({})
      }
    }).catch(() => {
      if (alive) setDetail(null)
    }).finally(() => {
      if (alive) setLoadingDetail(false)
    })
    return () => { alive = false }
  }, [selectedId])

  const selectedSummary = useMemo(() => blueprints.find((item) => item.id === selectedId) ?? null, [blueprints, selectedId])
  const workflow = detail?.spec
  const inputSpecs = workflow?.inputs_schema ?? selectedSummary?.inputs_schema ?? {}

  const loadSample = () => {
    if (detail) setInputs({ ...detail.sample_inputs })
    else if (selectedSummary) setInputs({ ...selectedSummary.sample_inputs })
  }

  const run = async () => {
    if (selectedId === null) return
    setPageError(null)
    try {
      await onStartRun(selectedId, inputs, false)
    } catch (error) {
      setPageError(error instanceof Error ? error.message : '启动运行失败')
    }
  }

  const validate = async () => {
    setEditorError(null)
    try {
      setValidation(await apiClient.validateBlueprint(yaml))
    } catch (error) {
      setEditorError(error instanceof Error ? error.message : '校验请求失败')
    }
  }

  const save = async () => {
    if (validation?.valid === false || validation?.valid === undefined) {
      setEditorError('请先通过 YAML 校验')
      return
    }
    setSaving(true)
    setEditorError(null)
    try {
      const saved = await apiClient.createBlueprint(yaml)
      onBlueprintsChange?.()
      setEditorOpen(false)
      setSelectedId(saved.id)
    } catch (error) {
      setEditorError(error instanceof Error ? error.message : '保存失败')
    } finally {
      setSaving(false)
    }
  }

  const remove = async () => {
    if (selectedSummary === null || selectedSummary.is_builtin) return
    if (window.confirm(`确认删除蓝图「${selectedSummary.name}」吗` ) === false) return
    setPageError(null)
    try {
      await apiClient.deleteBlueprint(selectedSummary.id)
      onBlueprintsChange?.()
      setSelectedId(blueprints.find((item) => item.id !== selectedSummary.id)?.id ?? null)
    } catch (error) {
      setPageError(error instanceof Error ? error.message : '删除蓝图失败')
    }
  }

  return (
    <div className="page-wrap">
      <header style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 16, marginBottom: 24 }}>
        <div><p className="muted" style={{ margin: '0 0 6px', fontSize: 12 }}>流程目录</p><h1 style={{ margin: 0, fontSize: 26, letterSpacing: '-0.03em' }}>商业蓝图</h1><p className="secondary" style={{ margin: '8px 0 0', fontSize: 13 }}>把重复工作拆成可复用、可审计的执行流程</p></div>
        <button type="button" className="button button-primary" onClick={() => { setYaml(starterYaml); setValidation(null); setEditorError(null); setEditorOpen(true) }}><Plus size={16} strokeWidth={1.5} />新建自定义 SOP</button>
      </header>
      {pageError ? <div role="alert" style={{ marginBottom: 16, padding: '10px 14px', borderRadius: 10, background: 'var(--danger-bg)', color: 'var(--danger-text)', fontSize: 12 }}>{pageError}</div> : null}

      <div className="blueprint-grid">{blueprints.map((blueprint) => <button key={blueprint.id} type="button" onClick={() => setSelectedId(blueprint.id)} className="card" style={{ border: selectedId === blueprint.id ? '1.5px solid var(--accent)' : '1px solid var(--line)', padding: 20, textAlign: 'left', color: 'inherit' }}><div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}><span className="status-badge neutral">{blueprint.category ?? '未分类'}</span><span className="muted font-mono" style={{ fontSize: 10 }}>{blueprint.is_builtin ? '内置' : '自定义'} · <span className="tabular-nums">v{blueprint.version}</span></span></div><h2 style={{ margin: '16px 0 6px', fontSize: 16 }}>{blueprint.name}</h2><p className="secondary" style={{ margin: 0, minHeight: 42, fontSize: 12, lineHeight: 1.6 }}>{blueprint.description ?? '暂无描述'}</p><div style={{ display: 'flex', gap: 16, marginTop: 18, paddingTop: 14, borderTop: '1px solid var(--line)' }}><Info label="变现路径" value={blueprint.monetization_model ?? '—'} /><Info label="人工耗时" value={`${blueprint.estimated_manual_minutes ?? 0} 分钟`} numeric /></div><div style={{ display: 'flex', justifyContent: 'space-between', marginTop: 14, color: 'var(--text-muted)', fontSize: 11 }}><span className="tabular-nums">{blueprint.step_count} 个步骤</span><span className="font-mono">{blueprint.id}</span></div></button>)}</div>

      <section className="card" style={{ padding: 20, marginTop: 16 }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, marginBottom: 18 }}><div><h2 style={{ margin: 0, fontSize: 16 }}>{detail?.name ?? selectedSummary?.name ?? '选择蓝图'}</h2><p className="muted" style={{ margin: '5px 0 0', fontSize: 12 }}>{loadingDetail ? '正在载入蓝图详情' : detail?.description ?? '查看步骤图和运行输入'}</p></div>{selectedSummary && selectedSummary.is_builtin === false ? <button type="button" className="button button-danger" onClick={() => void remove()}><Trash2 size={15} strokeWidth={1.5} />删除蓝图</button> : null}</div>
        {detail ? <div className="section-grid"><DagCanvas dag={detail.dag} workflow={detail.spec} /><div><h3 style={{ margin: '0 0 14px', fontSize: 14 }}>运行输入</h3><div style={{ display: 'grid', gap: 12 }}>{Object.entries(inputSpecs).map(([name, spec]) => <InputField key={name} name={name} spec={spec} value={inputs[name]} onChange={(value) => setInputs((current) => ({ ...current, [name]: value }))} />)}</div><div style={{ display: 'flex', gap: 8, marginTop: 16 }}><button type="button" className="button button-secondary" onClick={loadSample}><RefreshCw size={15} strokeWidth={1.5} />载入示例输入</button><button type="button" className="button button-primary" style={{ flex: 1 }} onClick={() => void run()}>立即运行</button></div></div></div> : <div className="surface-raised" style={{ minHeight: 260, borderRadius: 10, display: 'grid', placeItems: 'center', color: 'var(--text-muted)', fontSize: 13 }}>{selectedId ? '正在载入蓝图' : '请选择一套蓝图'}</div>}
      </section>

      {editorOpen ? <div className="modal-backdrop"><section className="modal" role="dialog" aria-modal="true" aria-label="新建自定义 SOP"><header style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}><div><h2 style={{ margin: 0, fontSize: 18 }}>新建自定义 SOP</h2><p className="muted" style={{ margin: '6px 0 0', fontSize: 12 }}>使用后端同一套 YAML 解析器校验步骤和 DAG</p></div><button type="button" className="icon-button" onClick={() => setEditorOpen(false)} aria-label="关闭编辑器"><X size={18} strokeWidth={1.5} /></button></header><div className="split-grid" style={{ marginTop: 20 }}><div><label className="label" htmlFor="yaml-editor">YAML 内容</label><textarea id="yaml-editor" className="textarea font-mono" rows={25} value={yaml} onChange={(event) => { setYaml(event.target.value); setValidation(null) }} /></div><div><div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6 }}><Code2 size={16} strokeWidth={1.5} /><span className="label" style={{ margin: 0 }}>校验结果</span></div><div className="surface-raised" style={{ borderRadius: 10, minHeight: 200, padding: 16 }}>{validation?.valid ? <div><span className="status-badge success">YAML 有效</span><p className="secondary" style={{ fontSize: 12, lineHeight: 1.6 }}>蓝图 {validation.workflow?.name ?? ''} 已通过解析，可保存并生成 {validation.dag?.layers.length ?? 0} 层 DAG。</p></div> : validation ? <div><span className="status-badge danger">校验失败</span><p style={{ color: 'var(--danger-text)', fontSize: 12, lineHeight: 1.6 }}>{validation.error ?? 'YAML 内容无法解析'}</p></div> : <p className="muted" style={{ margin: 0, fontSize: 12 }}>点击校验并预览 DAG</p>}</div>{editorError ? <p role="alert" style={{ color: 'var(--danger-text)', fontSize: 12 }}>{editorError}</p> : null}</div></div><footer style={{ display: 'flex', justifyContent: 'flex-end', gap: 8, marginTop: 20, paddingTop: 16, borderTop: '1px solid var(--line)' }}><button type="button" className="button button-secondary" onClick={() => void validate()}>校验并预览 DAG</button><button type="button" className="button button-primary" onClick={() => void save()} disabled={saving}>{saving ? '保存中' : <><Save size={15} strokeWidth={1.5} />保存蓝图</>}</button></footer></section></div> : null}
    </div>
  )
}

function Info({ label, value, numeric = false }: { label: string; value: string; numeric?: boolean }) { return <div style={{ minWidth: 0 }}><div className="muted" style={{ fontSize: 11 }}>{label}</div><div className={`${numeric ? 'tabular-nums' : ''}`} style={{ marginTop: 3, maxWidth: 130, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', fontSize: 12, fontWeight: 600 }}>{value}</div></div> }
function InputField({ name, spec, value, onChange }: { name: string; spec: { type: string; required: boolean; default?: unknown; description?: string | null }; value: unknown; onChange: (value: unknown) => void }) {
  const type = spec.type.toLowerCase()
  const raw = value ?? spec.default ?? ''
  const display = typeof raw === 'object' ? JSON.stringify(raw, null, 2) : String(raw)
  return <div><label className="label" htmlFor={`input-${name}`}>{name}{spec.required ? ' · 必填' : ' · 可选'}</label>{spec.description ? <p className="muted" style={{ margin: '-2px 0 6px', fontSize: 11 }}>{spec.description}</p> : null}{type === 'json' || type === 'object' ? <textarea id={`input-${name}`} className="textarea font-mono" rows={4} value={display} onChange={(event) => { try { onChange(JSON.parse(event.target.value)) } catch { onChange(event.target.value) } }} /> : <input id={`input-${name}`} className="input" type={type === 'number' ? 'number' : 'text'} value={display} onChange={(event) => onChange(type === 'number' ? Number(event.target.value) : event.target.value)} />}</div>
}
