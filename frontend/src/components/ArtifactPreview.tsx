import { Check, Copy, Download, FileCode2, FileJson, FileText } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import type { ArtifactDetail, ArtifactMeta } from '../types'
import { apiClient } from '../api/client'

interface ArtifactPreviewProps {
  artifact: ArtifactMeta | ArtifactDetail
  content?: unknown
}

function artifactKind(artifact: ArtifactMeta): 'md' | 'json' | 'html' | 'text' {
  const name = artifact.name.toLowerCase()
  if (name.endsWith('.md') || artifact.mime_type.includes('markdown')) return 'md'
  if (name.endsWith('.json') || artifact.mime_type.includes('json')) return 'json'
  if (name.endsWith('.html') || artifact.mime_type.includes('html')) return 'html'
  return 'text'
}

function textContent(content: unknown): string {
  if (typeof content === 'string') return content
  try {
    return JSON.stringify(content ?? {}, null, 2)
  } catch {
    return String(content)
  }
}

export function ArtifactPreview({ artifact, content }: ArtifactPreviewProps) {
  const [copied, setCopied] = useState(false)
  const [copyError, setCopyError] = useState<string | null>(null)
  const copyTimer = useRef<number | null>(null)
  const kind = artifactKind(artifact)
  const value = content === undefined && 'content' in artifact ? artifact.content : content
  const body = useMemo(() => textContent(value), [value])
  const Icon = kind === 'json' ? FileJson : kind === 'html' ? FileCode2 : FileText
  const isHtml = kind === 'html'

  useEffect(() => () => {
    if (copyTimer.current !== null) window.clearTimeout(copyTimer.current)
  }, [])

  const copy = async () => {
    setCopyError(null)
    if (navigator.clipboard?.writeText === undefined) {
      setCopied(false)
      setCopyError('当前环境不支持复制')
      return
    }
    try {
      await navigator.clipboard.writeText(body)
      setCopied(true)
      if (copyTimer.current !== null) window.clearTimeout(copyTimer.current)
      copyTimer.current = window.setTimeout(() => {
        setCopied(false)
        copyTimer.current = null
      }, 1400)
    } catch {
      setCopied(false)
      setCopyError('复制失败，请手动复制')
    }
  }

  return (
    <article className="card" style={{ padding: 20 }} aria-label={`产物预览 ${artifact.name}`}>
      <header style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, marginBottom: 16 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, minWidth: 0 }}>
          <div className="surface-raised" style={{ width: 34, height: 34, borderRadius: 10, display: 'grid', placeItems: 'center', flexShrink: 0 }}><Icon size={17} strokeWidth={1.5} /></div>
          <div style={{ minWidth: 0 }}><h3 style={{ margin: 0, fontSize: 14, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{artifact.name}</h3><span className="muted font-mono" style={{ fontSize: 10 }}>{artifact.mime_type}</span></div>
        </div>
        <div style={{ display: 'flex', gap: 4, flexShrink: 0 }}>
          {isHtml ? null : <button type="button" className="button button-secondary" onClick={() => void copy()}><span>{copied ? '已复制' : copyError ?? '复制'}</span>{copied ? <Check size={15} strokeWidth={1.5} /> : <Copy size={15} strokeWidth={1.5} />}</button>}
          <a className="button button-quiet" href={apiClient.artifactDownloadUrl(artifact.artifact_id)} download={artifact.name}><Download size={15} strokeWidth={1.5} /><span>下载</span></a>
        </div>
      </header>
      {kind === 'html' ? <iframe sandbox="" srcDoc={body} title={`${artifact.name} 预览`} style={{ width: '100%', minHeight: 460, display: 'block', border: '1px solid var(--line)', borderRadius: 10, background: 'white' }} /> : <pre className={kind === 'md' ? 'artifact-markdown' : 'surface-raised font-mono'} style={{ margin: 0, borderRadius: 10, padding: 16, minHeight: 220, maxHeight: 520, overflow: 'auto', whiteSpace: kind === 'md' ? 'pre-wrap' : 'pre-wrap', color: 'var(--text-secondary)', fontSize: kind === 'md' ? 13 : 12, lineHeight: 1.7 }}>{body}</pre>}
    </article>
  )
}
