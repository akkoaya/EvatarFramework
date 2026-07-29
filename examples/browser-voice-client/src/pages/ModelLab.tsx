import { useQuery } from '@tanstack/react-query'
import { Mic, Play, Send, Square, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { api, type Capability, type TestResult } from '../api'
import { EmptyState, ErrorBox, PageHeader, Panel } from '../components'

export function ModelLab() {
  const [tab, setTab] = useState<Capability>('asr')
  const providers = useQuery({ queryKey: ['providers'], queryFn: api.providers })
  const available = providers.data?.items.filter(item => item.capability === tab && item.enabled) || []
  const [providerId, setProviderId] = useState('')
  const [result, setResult] = useState<TestResult>()
  const [error, setError] = useState<unknown>()
  const [running, setRunning] = useState(false)
  const [recording, setRecording] = useState(false)
  const [audio, setAudio] = useState<Blob>()
  const [ttsUrl, setTtsUrl] = useState<string>()
  const recorderRef = useRef<MediaRecorder | undefined>(undefined)
  const streamRef = useRef<MediaStream | undefined>(undefined)
  const abortRef = useRef<AbortController | undefined>(undefined)
  useEffect(() => { setProviderId(available.find(item => item.is_default)?.id || available[0]?.id || ''); setResult(undefined); setError(undefined) }, [tab, providers.data])
  useEffect(() => () => { abortRef.current?.abort(); streamRef.current?.getTracks().forEach(track => track.stop()); if (ttsUrl) URL.revokeObjectURL(ttsUrl) }, [ttsUrl])
  const run = async (action: () => Promise<TestResult>, retainPartial = false) => { setRunning(true); setError(undefined); if (!retainPartial) setResult(undefined); try { setResult(await action()) } catch (cause) { setError(cause) } finally { setRunning(false) } }
  const record = async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } }); streamRef.current = stream
      const chunks: Blob[] = []; const recorder = new MediaRecorder(stream); recorderRef.current = recorder
      recorder.ondataavailable = event => event.data.size && chunks.push(event.data)
      recorder.onstop = () => { setAudio(new Blob(chunks, { type: recorder.mimeType || 'audio/webm' })); stream.getTracks().forEach(track => track.stop()); setRecording(false) }
      recorder.start(); setRecording(true)
    } catch (cause) { setError(cause) }
  }
  const cancel = () => { abortRef.current?.abort(); setRunning(false) }
  return <>
    <PageHeader title="模型实验室" description="直接测试单个远程供应商，不启动完整语音会话。" />
    <div className="tabs" role="tablist">{(['asr', 'llm', 'tts'] as Capability[]).map(item => <button key={item} role="tab" aria-selected={tab === item} onClick={() => setTab(item)}>{item.toUpperCase()}</button>)}</div>
    {providers.error && <ErrorBox error={providers.error} />}
    <Panel>{!available.length ? <EmptyState title={`没有可用的 ${tab.toUpperCase()} 供应商`} detail="请先在供应商页面添加并启用一个端点。" /> : <div className="lab-layout"><div className="lab-input"><label>测试供应商<select value={providerId} onChange={event => setProviderId(event.target.value)}>{available.map(item => <option key={item.id} value={item.id}>{item.name}{item.is_default ? '（默认）' : ''}</option>)}</select></label>{tab === 'asr' && <AsrInput audio={audio} recording={recording} onRecord={record} onStop={() => recorderRef.current?.stop()} onFile={setAudio} onRun={() => audio && void run(() => api.testAsr(providerId, audio))} running={running} />}{tab === 'llm' && <LlmInput running={running} onRun={(system, prompt) => { const controller = new AbortController(); abortRef.current = controller; setResult({ ok: true, output: '' }); void run(() => api.testLlm(providerId, system, prompt, controller.signal, output => setResult({ ok: true, output })), true) }} />}{tab === 'tts' && <TtsInput running={running} onRun={text => { const controller = new AbortController(); abortRef.current = controller; setRunning(true); setError(undefined); void api.testTts(providerId, text, controller.signal).then(value => { if (ttsUrl) URL.revokeObjectURL(ttsUrl); setTtsUrl(URL.createObjectURL(value.blob)); setResult({ ok: true, latency_ms: value.latencyMs, metadata: { sample_rate: value.sampleRate, bytes: value.blob.size } }) }).catch(setError).finally(() => setRunning(false)) }} />}{running && <button className="button secondary" onClick={cancel}><X />取消请求</button>}</div><div className="lab-output"><h3>响应</h3>{error ? <ErrorBox error={error} /> : result ? <><pre>{result.output || (running ? '等待首个响应...' : result.ok ? '请求成功' : result.message || '请求失败')}</pre><dl className="metadata"><div><dt>总耗时</dt><dd>{result.latency_ms ?? '-'} ms</dd></div>{result.first_token_ms !== undefined && <div><dt>首响应</dt><dd>{result.first_token_ms} ms</dd></div>}{result.metadata && Object.entries(result.metadata).map(([key, value]) => <div key={key}><dt>{key}</dt><dd>{String(value ?? '-')}</dd></div>)}</dl>{ttsUrl && <audio controls autoPlay src={ttsUrl} />}</> : <div className="result-placeholder">运行测试后，响应与耗时将显示在这里。</div>}</div></div>}</Panel>
  </>
}

function AsrInput({ audio, recording, running, onRecord, onStop, onFile, onRun }: { audio?: Blob; recording: boolean; running: boolean; onRecord: () => void; onStop: () => void; onFile: (audio: Blob) => void; onRun: () => void }) {
  return <><label>音频文件<input type="file" accept="audio/*" onChange={event => event.target.files?.[0] && onFile(event.target.files[0])} /></label><div className="inline-actions"><button className="button secondary" onClick={recording ? onStop : onRecord}>{recording ? <><Square />停止录音</> : <><Mic />录制样本</>}</button><button className="button primary" disabled={!audio || running} onClick={onRun}><Send />识别</button></div>{audio && <small>已选择 {(audio.size / 1024).toFixed(1)} KB 音频</small>}</>
}
function LlmInput({ running, onRun }: { running: boolean; onRun: (system: string, prompt: string) => void }) {
  const [system, setSystem] = useState('你是一个简洁的语音助手。'); const [prompt, setPrompt] = useState('用一句话介绍你自己。')
  return <><label>系统提示<textarea value={system} onChange={event => setSystem(event.target.value)} rows={3} /></label><label>用户消息<textarea value={prompt} onChange={event => setPrompt(event.target.value)} rows={6} /></label><button className="button primary" disabled={!prompt.trim() || running} onClick={() => onRun(system, prompt)}><Send />发送</button></>
}
function TtsInput({ running, onRun }: { running: boolean; onRun: (text: string) => void }) {
  const [text, setText] = useState('你好，这是 EvatarFramework 远程语音合成测试。')
  return <><label>合成文本<textarea value={text} onChange={event => setText(event.target.value)} rows={7} /></label><button className="button primary" disabled={!text.trim() || running} onClick={() => onRun(text)}><Play />合成并播放</button></>
}
