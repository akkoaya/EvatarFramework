import { useQuery } from '@tanstack/react-query'
import { Activity, BrainCircuit, Clock3, Gauge, Volume2 } from 'lucide-react'
import type { ReactNode } from 'react'
import { useEffect, useState } from 'react'
import { api, type BenchmarkRunDetail, type BenchmarkRunSummary, type BenchmarkStage } from '../api'
import { Badge, EmptyState, ErrorBox, PageHeader, Panel } from '../components'

const stageLabels: Record<string, string> = {
  asr: 'ASR 首字',
  llm: 'LLM 首 token',
  tts: 'TTS 首音频',
  end_to_end: '端到端首播',
}

const stageIcons: Record<string, ReactNode> = {
  asr: <Activity size={17} />,
  llm: <BrainCircuit size={17} />,
  tts: <Volume2 size={17} />,
  end_to_end: <Clock3 size={17} />,
}

const formatMs = (value: number | undefined | null) => (value == null ? '-' : `${Math.round(value)} ms`)

function hardwareValue(detail: BenchmarkRunDetail, key: string): string {
  const value = detail.hardware[key]
  return value == null || value === '' ? '-' : String(value)
}

function stageMetric(stage: BenchmarkStage | undefined, metric: 'first_response_ms' | 'duration_ms') {
  return stage?.[metric] || undefined
}

function RunDetail({ run }: { run: BenchmarkRunDetail }) {
  const stages = ['asr', 'llm', 'tts', 'end_to_end']
  const providers = (run.hardware.providers as Record<string, string> | undefined) || {}
  return <>
    <div className="metric-grid">
      {stages.map(stage => {
        const value = stageMetric(run.stages[stage], 'first_response_ms') || stageMetric(run.stages[stage], 'duration_ms')
        return <Panel className="metric-panel" key={stage}><div className="metric-icon">{stageIcons[stage] || <Gauge size={17} />}</div><div><span>{stageLabels[stage] || stage}</span><strong>{formatMs(value?.p50)}</strong><small>p95 {formatMs(value?.p95)} · {run.stages[stage]?.ok ?? 0}/{run.stages[stage]?.count ?? 0} 通过</small></div><Badge tone={run.stages[stage]?.failed ? 'bad' : 'good'}>{run.stages[stage]?.failed ? 'FAIL' : 'OK'}</Badge></Panel>
      })}
    </div>
    <Panel title="硬件画像" description={`平台 ${hardwareValue(run, 'platform')} · ${hardwareValue(run, 'cpu')} · ${hardwareValue(run, 'cores')} 核 · ${hardwareValue(run, 'gpu') || '无 GPU'}`}>
      <dl className="metadata">
        <div><dt>内存</dt><dd>{hardwareValue(run, 'memory_gb') || '-'} GB</dd></div>
        <div><dt>Python</dt><dd>{hardwareValue(run, 'python')}</dd></div>
        <div><dt>框架</dt><dd>{hardwareValue(run, 'framework')}</dd></div>
        <div><dt>ASR</dt><dd>{providers.asr || '-'}</dd></div>
        <div><dt>LLM</dt><dd>{providers.llm || '-'}</dd></div>
        <div><dt>TTS</dt><dd>{providers.tts || '-'}</dd></div>
      </dl>
    </Panel>
    <Panel title="阶段延迟" description="p50/p95 与平均值，单位毫秒；duration 仅作吞吐诊断，不代表首响应">
      <div className="table-wrap"><table><thead><tr><th>阶段</th><th>p50</th><th>p95</th><th>均值</th><th>最小 / 最大</th><th>样本</th></tr></thead><tbody>
        {stages.map(stage => {
          const first = stageMetric(run.stages[stage], 'first_response_ms')
          const duration = stageMetric(run.stages[stage], 'duration_ms')
          const metric = first || duration
          return <tr key={stage}><td>{stageLabels[stage] || stage}</td><td>{formatMs(metric?.p50)}</td><td>{formatMs(metric?.p95)}</td><td>{formatMs(metric?.mean)}</td><td>{formatMs(metric?.min)} / {formatMs(metric?.max)}</td><td>{run.stages[stage]?.count ?? 0}</td></tr>
        })}
      </tbody></table></div>
    </Panel>
  </>
}

export function Benchmarks() {
  const runs = useQuery({ queryKey: ['benchmarks'], queryFn: api.benchmarks })
  const [selected, setSelected] = useState('')
  useEffect(() => {
    if (!selected && runs.data?.items[0]) setSelected(runs.data.items[0].run_id)
  }, [runs.data, selected])
  const detail = useQuery({
    queryKey: ['benchmark', selected],
    queryFn: () => api.benchmark(selected),
    enabled: Boolean(selected),
  })
  return <>
    <PageHeader title="基准测试" description="查看阶段与脚本化会话基准的运行结果、硬件画像和延迟分布。" />
    {runs.error && <ErrorBox error={runs.error} />}
    {!runs.isPending && !runs.data?.items.length && <Panel><EmptyState title="还没有基准运行" detail="使用 `python -m evatar_framework.benchmark run` 创建第一条基线。" /></Panel>}
    {Boolean(runs.data?.items.length) && <>
      <Panel title="运行列表" description="选择一次运行查看完整延迟摘要">
        <div className="table-wrap"><table><thead><tr><th>运行 ID</th><th>轨道</th><th>重复</th><th>状态</th><th>创建时间</th><th>端到端 p95</th></tr></thead><tbody>
          {runs.data?.items.map((item: BenchmarkRunSummary) => <tr key={item.run_id} className={selected === item.run_id ? 'selected-row' : undefined} onClick={() => setSelected(item.run_id)}><td>{item.run_id}</td><td>{item.track}</td><td>{item.repeat}</td><td><Badge tone={item.status === 'completed' ? 'good' : 'bad'}>{item.status.toUpperCase()}</Badge></td><td>{new Date(item.created_at).toLocaleString()}</td><td>{formatMs(item.stages.end_to_end?.duration_ms?.p95 ?? item.stages.asr?.first_response_ms?.p95)}</td></tr>)}
        </tbody></table></div>
      </Panel>
      {detail.isPending && <Panel><div className="loading">加载运行详情...</div></Panel>}
      {detail.error && <ErrorBox error={detail.error} />}
      {detail.data && <RunDetail run={detail.data} />}
    </>}
  </>
}
