import { useQuery } from '@tanstack/react-query'
import { ArrowRight, CircleCheck, CircleX, Server } from 'lucide-react'
import { Link } from 'react-router-dom'
import { api, type Capability } from '../api'
import { Badge, ErrorBox, PageHeader, Panel } from '../components'

const labels: Record<Capability, string> = { asr: '语音识别', llm: '语言模型', tts: '语音合成' }

export function Overview() {
  const health = useQuery({ queryKey: ['health'], queryFn: api.health, refetchInterval: 15_000 })
  const capabilities = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities })

  return <>
    <PageHeader title="运行概览" description="检查框架服务以及会话所需的远程模型能力。" />
    <div className="metric-grid">
      <Panel className="metric-panel"><div className="metric-icon"><Server /></div><div><span>框架服务</span><strong>{health.isPending ? '检查中' : health.isSuccess ? '可用' : '不可用'}</strong></div><Badge tone={health.isSuccess ? 'good' : health.isPending ? 'neutral' : 'bad'}>{health.isSuccess ? 'ONLINE' : health.isPending ? 'WAIT' : 'ERROR'}</Badge></Panel>
      <Panel className="metric-panel"><div className="metric-icon"><CircleCheck /></div><div><span>已配置能力</span><strong>{capabilities.data?.items.filter(item => item.configured).length ?? 0} / 3</strong></div></Panel>
      <Panel className="metric-panel"><div className="metric-icon"><CircleX /></div><div><span>待配置能力</span><strong>{capabilities.data?.items.filter(item => !item.configured).length ?? 3}</strong></div></Panel>
    </div>
    {(health.error || capabilities.error) && <ErrorBox error={health.error || capabilities.error} />}
    <Panel title="默认能力" description="新会话会在启动时解析当前启用的默认供应商。">
      <div className="capability-list">
        {(['asr', 'llm', 'tts'] as Capability[]).map(capability => {
          const state = capabilities.data?.items.find(item => item.capability === capability)
          return <div className="capability-row" key={capability}><div><span className="capability-code">{capability.toUpperCase()}</span><div><strong>{labels[capability]}</strong><small>{state?.default_provider_name || '尚未选择默认供应商'}</small></div></div><div><Badge tone={state?.configured ? 'good' : 'warn'}>{state?.configured ? 'READY' : 'SETUP'}</Badge><Link className="icon-button" aria-label={`配置${labels[capability]}`} to={`/providers?capability=${capability}`}><ArrowRight /></Link></div></div>
        })}
      </div>
    </Panel>
  </>
}
