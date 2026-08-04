import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, Pencil, Plus, Power, Radio, Trash2, X } from 'lucide-react'
import { FormEvent, useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api, type AdapterSchema, type Capability, type Provider, type ProviderInput } from '../api'
import { Badge, EmptyState, ErrorBox, PageHeader, Panel } from '../components'

const HIDDEN = '[__HIDDEN__]'
const labels: Record<Capability, string> = { asr: 'ASR', llm: 'LLM', tts: 'TTS' }
const localTtsAdapter = 'sherpa-melo-tts'

function ProviderDialog({ schemas, provider, initialCapability, onClose }: { schemas: AdapterSchema[]; provider?: Provider; initialCapability: Capability; onClose: () => void }) {
  const client = useQueryClient()
  const [capability, setCapability] = useState(provider?.capability || initialCapability)
  const compatible = useMemo(() => schemas.filter(item => item.capability === capability), [capability, schemas])
  const [adapterId, setAdapterId] = useState(provider?.adapter || compatible[0]?.id || '')
  const schema = schemas.find(item => item.id === adapterId)
  useEffect(() => { if (!compatible.some(item => item.id === adapterId)) setAdapterId(compatible[0]?.id || '') }, [adapterId, compatible])
  const mutation = useMutation({
    mutationFn: (input: ProviderInput) => provider ? api.updateProvider(provider.id, input) : api.createProvider(input),
    onSuccess: async () => { await client.invalidateQueries({ queryKey: ['providers'] }); await client.invalidateQueries({ queryKey: ['capabilities'] }); onClose() },
  })
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const values = new FormData(event.currentTarget)
    const settings: Record<string, unknown> = {}
    const secrets: Record<string, string> = {}
    schema?.fields.forEach(field => {
      const raw = String(values.get(field.name) ?? '')
      if (field.kind === 'secret') secrets[field.name] = raw
      else if (!['base_url', 'model'].includes(field.name)) settings[field.name] = field.kind === 'number' && raw ? Number(raw) : raw
    })
    mutation.mutate({ capability, adapter: adapterId, name: String(values.get('name')), base_url: String(values.get('base_url')), model: String(values.get('model')), settings, secrets, enabled: values.get('enabled') === 'on', is_default: provider?.is_default ?? false })
  }
  return <div className="modal-layer" role="presentation"><div className="dialog" role="dialog" aria-modal="true" aria-labelledby="provider-dialog-title">
    <header><div><h2 id="provider-dialog-title">{provider ? '编辑供应商' : '添加供应商'}</h2><p>凭据只会加密保存并由后端发送给模型服务。</p></div><button className="icon-button" onClick={onClose} aria-label="关闭"><X /></button></header>
    <form onSubmit={submit}>
      <div className="form-grid">
        <label>能力<select value={capability} disabled={Boolean(provider)} onChange={event => setCapability(event.target.value as Capability)}>{Object.entries(labels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
        <label>适配器<select value={adapterId} onChange={event => setAdapterId(event.target.value)}>{compatible.map(item => <option key={item.id} value={item.id}>{item.label}</option>)}</select></label>
        <label className="span-2">显示名称<input name="name" required defaultValue={provider?.name} placeholder="例如：本地推理服务" /></label>
        <label className="span-2">基础 URL<input name="base_url" type={adapterId === localTtsAdapter || adapterId === 'piper' ? 'text' : 'url'} required defaultValue={provider?.base_url || (adapterId === localTtsAdapter ? 'local://sherpa-melo-tts' : adapterId === 'piper' ? 'local://piper' : '')} placeholder={adapterId === localTtsAdapter ? 'local://sherpa-melo-tts' : adapterId === 'piper' ? 'local://piper' : 'https://provider.example/v1'} /></label>
        <label className="span-2">模型 ID<input name="model" required defaultValue={provider?.model} placeholder="服务端公开的模型标识" /></label>
        {schema?.fields.map(field => {
          const existing = field.name === 'base_url' ? provider?.base_url : field.name === 'model' ? provider?.model : provider?.settings[field.name]
          const defaultValue = field.kind === 'secret' ? (provider?.secrets[field.name]?.configured ? HIDDEN : '') : String(existing ?? field.default ?? '')
          return <label key={field.name} className={field.kind === 'url' ? 'span-2' : ''}>{field.label}{field.kind === 'select' ? <select name={field.name} required={field.required} defaultValue={defaultValue}>{field.options?.map(option => { const value = typeof option === 'string' ? option : option.value; const label = typeof option === 'string' ? option : option.label; return <option key={value} value={value}>{label}</option> })}</select> : <input name={field.name} type={field.kind === 'secret' ? 'password' : field.kind === 'number' ? 'number' : field.kind === 'url' ? 'url' : 'text'} required={field.required && field.kind !== 'secret'} defaultValue={defaultValue} placeholder={field.placeholder} />}</label>
        })}
        <label className="check-field span-2"><input name="enabled" type="checkbox" defaultChecked={provider?.enabled ?? true} /> 启用此供应商</label>
      </div>
      {mutation.error && <ErrorBox error={mutation.error} />}
      <footer><button type="button" className="button secondary" onClick={onClose}>取消</button><button className="button primary" disabled={mutation.isPending || !schema}><Check />{mutation.isPending ? '保存中' : '保存'}</button></footer>
    </form>
  </div></div>
}

export function Providers() {
  const [params, setParams] = useSearchParams()
  const current = (params.get('capability') as Capability) || 'asr'
  const [editing, setEditing] = useState<Provider | 'new' | null>(null)
  const [testResult, setTestResult] = useState<string>()
  const client = useQueryClient()
  const schemas = useQuery({ queryKey: ['provider-schemas'], queryFn: api.schemas })
  const providers = useQuery({ queryKey: ['providers'], queryFn: api.providers })
  const refresh = async () => { await client.invalidateQueries({ queryKey: ['providers'] }); await client.invalidateQueries({ queryKey: ['capabilities'] }) }
  const remove = useMutation({ mutationFn: api.deleteProvider, onSuccess: refresh })
  const setDefault = useMutation({ mutationFn: api.setDefault, onSuccess: refresh })
  const toggle = useMutation({ mutationFn: (provider: Provider) => api.updateProvider(provider.id, { capability: provider.capability, adapter: provider.adapter, name: provider.name, base_url: provider.base_url, model: provider.model, settings: provider.settings, secrets: Object.fromEntries(Object.entries(provider.secrets).map(([name]) => [name, HIDDEN])), enabled: !provider.enabled, is_default: provider.is_default && !provider.enabled }), onSuccess: refresh })
  const test = useMutation({ mutationFn: api.testProvider, onSuccess: result => setTestResult(result.ok ? `连接成功，耗时 ${result.latency_ms ?? 0} ms` : result.message || '连接失败'), onError: error => setTestResult(error instanceof Error ? error.message : '连接失败') })
  const visible = providers.data?.items.filter(item => item.capability === current) || []
  return <>
    <PageHeader title="模型供应商" description="配置远程端点或进程内 sherpa-onnx；框架不会启动模型服务。" actions={<button className="button primary" onClick={() => setEditing('new')}><Plus />添加供应商</button>} />
    <div className="tabs" role="tablist">{(['asr', 'llm', 'tts'] as Capability[]).map(capability => <button role="tab" aria-selected={current === capability} key={capability} onClick={() => setParams({ capability })}>{labels[capability]}</button>)}</div>
    {(schemas.error || providers.error) && <ErrorBox error={schemas.error || providers.error} />}
    {testResult && <div className="notice"><Radio />{testResult}<button className="icon-button" onClick={() => setTestResult(undefined)} aria-label="关闭"><X /></button></div>}
    <Panel>{providers.isPending ? <div className="loading">加载供应商...</div> : !visible.length ? <EmptyState title={`尚未配置 ${labels[current]}`} detail="添加一个远程模型服务，然后将其设为默认。" /> : <div className="table-wrap"><table><thead><tr><th>名称</th><th>适配器</th><th>模型</th><th>状态</th><th>默认</th><th className="actions-cell">操作</th></tr></thead><tbody>{visible.map(provider => <tr key={provider.id}><td><strong>{provider.name}</strong><small>{provider.base_url}</small></td><td>{schemas.data?.adapters.find(item => item.id === provider.adapter)?.label || provider.adapter}</td><td>{provider.model || '-'}</td><td><Badge tone={provider.enabled ? 'good' : 'neutral'}>{provider.enabled ? 'ENABLED' : 'DISABLED'}</Badge></td><td>{provider.is_default ? <Badge tone="good">DEFAULT</Badge> : <button className="text-button" disabled={!provider.enabled || setDefault.isPending} onClick={() => setDefault.mutate(provider.id)}>设为默认</button>}</td><td className="actions-cell"><button className="icon-button" title="测试连接" aria-label="测试连接" disabled={!provider.enabled || test.isPending} onClick={() => test.mutate(provider.id)}><Radio /></button><button className="icon-button" title={provider.enabled ? '停用' : '启用'} aria-label={provider.enabled ? '停用' : '启用'} onClick={() => toggle.mutate(provider)}><Power /></button><button className="icon-button" title="编辑" aria-label="编辑" onClick={() => setEditing(provider)}><Pencil /></button><button className="icon-button danger" title="删除" aria-label="删除" onClick={() => confirm(`删除供应商“${provider.name}”？`) && remove.mutate(provider.id)}><Trash2 /></button></td></tr>)}</tbody></table></div>}</Panel>
    {editing && schemas.data && <ProviderDialog schemas={schemas.data.adapters} provider={editing === 'new' ? undefined : editing} initialCapability={current} onClose={() => setEditing(null)} />}
  </>
}
