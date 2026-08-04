import { Room, RoomEvent, Track, createLocalAudioTrack, type LocalAudioTrack, type RemoteParticipant, type RemoteTrack } from 'livekit-client'
import { Activity, BrainCircuit, Clock3, Mic, PhoneOff, Radio, RotateCcw, Volume2 } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Badge, ErrorBox, PageHeader, Panel } from '../components'
import { api, type VoiceHealth } from '../api'

type SessionState = 'idle' | 'connecting' | 'listening' | 'thinking' | 'speaking' | 'interrupted' | 'error'
type WakeMode = 'disabled' | 'continuous' | 'wake_each_turn'
type MetricComponent = 'eou' | 'asr' | 'llm' | 'tts' | 'end_to_end'
interface SessionEvent { version: 1; kind?: string; name: string; timestamp?: string; payload: Record<string, unknown> }
export type TranscriptRole = 'user' | 'assistant'
export interface TranscriptEntry { final: boolean; text: string; role: TranscriptRole; correlation_id?: string; timestamp?: string }
export interface PipelineMetric {
  component: MetricComponent
  duration_ms?: number
  first_response_ms?: number
  audio_duration_ms?: number
  transcription_ms?: number
  tokens_per_second?: number
  timestamp?: string
}

const labels: Record<SessionState, string> = { idle: '空闲', connecting: '连接中', listening: '正在聆听', thinking: '正在思考', speaking: '正在播放', interrupted: '已打断', error: '错误' }
const metricLabels: Record<MetricComponent, string> = { eou: '端点检测', asr: 'ASR', llm: 'LLM', tts: 'TTS', end_to_end: '端到端' }

export function decodeSessionEvent(payload: Uint8Array, topic: string | undefined, expectedTopic: string): SessionEvent | undefined {
  if (topic !== expectedTopic) return undefined
  try {
    const event = JSON.parse(new TextDecoder().decode(payload)) as Partial<SessionEvent>
    if (event.version !== 1 || typeof event.name !== 'string' || !event.payload || typeof event.payload !== 'object') return undefined
    return event as SessionEvent
  } catch { return undefined }
}

const finiteNumber = (value: unknown) => typeof value === 'number' && Number.isFinite(value) ? value : undefined

export function audioLevelFromSamples(samples: ArrayLike<number>): number {
  if (!samples.length) return 0
  let power = 0
  for (let index = 0; index < samples.length; index += 1) {
    const normalized = (samples[index] - 128) / 128
    power += normalized * normalized
  }
  const rms = Math.sqrt(power / samples.length)
  const decibels = rms > 0 ? 20 * Math.log10(rms) : -60
  return Math.round(Math.max(0, Math.min(100, ((decibels + 60) / 57) * 100)))
}

export function metricFromSessionEvent(event: SessionEvent): PipelineMetric | undefined {
  if (event.kind !== 'metric' || event.name !== 'pipeline_metric') return undefined
  const component = event.payload.component
  if (!['eou', 'asr', 'llm', 'tts'].includes(String(component))) return undefined
  return {
    component: component as MetricComponent,
    duration_ms: finiteNumber(event.payload.duration_ms),
    first_response_ms: finiteNumber(event.payload.first_response_ms),
    audio_duration_ms: finiteNumber(event.payload.audio_duration_ms),
    transcription_ms: finiteNumber(event.payload.transcription_ms),
    tokens_per_second: finiteNumber(event.payload.tokens_per_second),
    timestamp: event.timestamp,
  }
}

export function endToEndMetric(speechEndedAt: string | undefined, playbackStartedAt: string | undefined): PipelineMetric | undefined {
  if (!speechEndedAt || !playbackStartedAt) return undefined
  const duration = Date.parse(playbackStartedAt) - Date.parse(speechEndedAt)
  if (!Number.isFinite(duration) || duration < 0) return undefined
  return { component: 'end_to_end', duration_ms: duration, timestamp: playbackStartedAt }
}

export const SESSION_CAPTURE_OPTIONS = {
  echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1,
} as const

const formatMs = (value: number | undefined) => value === undefined ? '-' : `${Math.round(value)} ms`
export const AGENT_CONNECTION_TIMEOUT_MS = 10_000
export const AGENT_REDISPATCH_TIMEOUT_MS = 15_000

export function isVoicePipelineReady(health: VoiceHealth | undefined): boolean {
  return health?.status === 'ready'
}

export function voiceHealthLabel(health: VoiceHealth | undefined): string {
  if (!health) return '无法确认'
  if (health.status === 'ready') return '就绪'
  if (health.status === 'degraded') return '降级'
  return '不可用'
}

export function isAgentParticipant(participant: Pick<RemoteParticipant, 'identity'>): boolean {
  return participant.identity.startsWith('agent-')
}

export function isRecoverableAgentError(event: SessionEvent): boolean {
  return event.kind === 'error' && (
    (event.name === 'agent_error' && event.payload.recoverable === true)
    || (event.name === 'stage_failed' && event.payload.retryable === true)
  )
}

export function transcriptFromSessionEvent(event: SessionEvent): TranscriptEntry | undefined {
  if (event.kind !== 'transcript' || !['transcript_partial', 'transcript_final'].includes(event.name)) return undefined
  if (typeof event.payload.text !== 'string' || !event.payload.text.trim()) return undefined
  const role = event.payload.role === 'assistant' ? 'assistant' : 'user'
  return {
    final: event.name === 'transcript_final',
    text: event.payload.text,
    role,
    correlation_id: typeof event.payload.correlation_id === 'string' ? event.payload.correlation_id : undefined,
    timestamp: event.timestamp,
  }
}

export function waitForAgentParticipant(room: Room, timeoutMs = AGENT_CONNECTION_TIMEOUT_MS): Promise<void> {
  if ([...room.remoteParticipants.values()].some(isAgentParticipant)) return Promise.resolve()
  return new Promise((resolve, reject) => {
    const cleanup = () => {
      clearTimeout(timeout)
      room.off(RoomEvent.ParticipantConnected, connected)
      room.off(RoomEvent.Disconnected, disconnected)
    }
    const connected = (participant: RemoteParticipant) => {
      if (!isAgentParticipant(participant)) return
      cleanup(); resolve()
    }
    const disconnected = () => { cleanup(); reject(new Error('等待 Agent 时会话已断开')) }
    const timeout = window.setTimeout(() => {
      cleanup(); reject(new Error('Agent 连接超时，请确认 Agent Worker 正在运行后重试'))
    }, timeoutMs)
    room.on(RoomEvent.ParticipantConnected, connected)
    room.on(RoomEvent.Disconnected, disconnected)
    if ([...room.remoteParticipants.values()].some(isAgentParticipant)) {
      cleanup(); resolve()
    }
  })
}

export function sessionTokenRequest(identity: string, wakeMode: WakeMode, wakeWord: string) {
  return {
    identity,
    wake_mode: wakeMode,
    wake_word: wakeMode === 'disabled' ? undefined : wakeWord.trim(),
  }
}

export function SessionTest() {
  const [state, setState] = useState<SessionState>('idle')
  const [detail, setDetail] = useState('')
  const [mode, setMode] = useState<WakeMode>('disabled')
  const [wakeWord, setWakeWord] = useState('Hi_Eva')
  const [devices, setDevices] = useState<MediaDeviceInfo[]>([])
  const [microphone, setMicrophone] = useState('')
  const [speaker, setSpeaker] = useState('')
  const [error, setError] = useState<unknown>()
  const [metrics, setMetrics] = useState<PipelineMetric[]>([])
  const [voiceHealth, setVoiceHealth] = useState<VoiceHealth | undefined>()
  const [transcripts, setTranscripts] = useState<TranscriptEntry[]>([])
  const [partialTranscript, setPartialTranscript] = useState<TranscriptEntry | undefined>()
  const [inputLevel, setInputLevel] = useState(0)
  const [vadActive, setVadActive] = useState(false)
  const roomRef = useRef<Room | undefined>(undefined)
  const microphoneRef = useRef<LocalAudioTrack | undefined>(undefined)
  const topicRef = useRef('evatar.framework.session.events')
  const speechEndedAtRef = useRef<string | undefined>(undefined)
  const audioElements = useRef(new Set<HTMLAudioElement>())
  const levelContextRef = useRef<AudioContext | undefined>(undefined)
  const levelSourceRef = useRef<MediaStreamAudioSourceNode | undefined>(undefined)
  const levelAnalyserRef = useRef<AnalyserNode | undefined>(undefined)
  const levelFrameRef = useRef<number | undefined>(undefined)
  const disconnecting = useRef(false)
  const awaitingAgent = useRef(false)
  const speakerRef = useRef(speaker)

  const refreshDevices = useCallback(async () => setDevices(await navigator.mediaDevices.enumerateDevices()), [])
  useEffect(() => { speakerRef.current = speaker }, [speaker])
  const applySpeaker = useCallback(async (element: HTMLAudioElement) => {
    const routed = element as HTMLAudioElement & { setSinkId?: (id: string) => Promise<void> }
    if (routed.setSinkId) await routed.setSinkId(speakerRef.current)
  }, [])
  useEffect(() => { for (const element of audioElements.current) void applySpeaker(element).catch(setError) }, [applySpeaker, speaker])

  const stopInputMeter = useCallback(() => {
    if (levelFrameRef.current !== undefined) cancelAnimationFrame(levelFrameRef.current)
    levelFrameRef.current = undefined
    levelSourceRef.current?.disconnect()
    levelSourceRef.current = undefined
    levelAnalyserRef.current = undefined
    const context = levelContextRef.current
    levelContextRef.current = undefined
    if (context && context.state !== 'closed') void context.close()
    setInputLevel(0)
  }, [])

  const startInputMeter = useCallback(async (track: LocalAudioTrack) => {
    stopInputMeter()
    if (!window.AudioContext) return
    const context = new AudioContext()
    const analyser = context.createAnalyser()
    analyser.fftSize = 512
    analyser.smoothingTimeConstant = 0.78
    const source = context.createMediaStreamSource(new MediaStream([track.mediaStreamTrack]))
    source.connect(analyser)
    levelContextRef.current = context
    levelSourceRef.current = source
    levelAnalyserRef.current = analyser
    await context.resume()
    const samples = new Uint8Array(analyser.fftSize)
    let smoothed = 0
    const draw = () => {
      if (levelAnalyserRef.current !== analyser) return
      analyser.getByteTimeDomainData(samples)
      const raw = audioLevelFromSamples(samples)
      smoothed = smoothed * 0.72 + raw * 0.28
      setInputLevel(Math.round(smoothed))
      levelFrameRef.current = requestAnimationFrame(draw)
    }
    draw()
  }, [stopInputMeter])

  const disconnect = useCallback(async () => {
    if (disconnecting.current) return
    disconnecting.current = true
    stopInputMeter()
    microphoneRef.current?.stop(); microphoneRef.current = undefined
    const room = roomRef.current; roomRef.current = undefined
    if (room && room.state !== 'disconnected') await room.disconnect()
    for (const element of audioElements.current) element.remove()
    audioElements.current.clear(); speechEndedAtRef.current = undefined
    awaitingAgent.current = false; setVadActive(false)
    setState('idle'); setDetail(''); disconnecting.current = false
  }, [stopInputMeter])

  useEffect(() => {
    void refreshDevices().catch(() => undefined)
    const refreshHealth = () => {
      void api.voiceHealth().then(setVoiceHealth).catch(() => setVoiceHealth(undefined))
    }
    refreshHealth()
    const healthTimer = window.setInterval(refreshHealth, 15_000)
    const beforeUnload = () => { stopInputMeter(); microphoneRef.current?.stop(); void roomRef.current?.disconnect() }
    window.addEventListener('beforeunload', beforeUnload)
    return () => { window.clearInterval(healthTimer); window.removeEventListener('beforeunload', beforeUnload); void disconnect() }
  }, [disconnect, refreshDevices, stopInputMeter])

  const attachAudio = useCallback(async (track: RemoteTrack) => {
    const element = track.attach() as HTMLAudioElement
    element.autoplay = true; element.hidden = true
    await applySpeaker(element); document.body.append(element); audioElements.current.add(element)
  }, [applySpeaker])

  const addMetric = useCallback((metric: PipelineMetric) => {
    setMetrics(previous => [metric, ...previous].slice(0, 20))
  }, [])

  const failSession = async (message: string) => {
    await disconnect()
    setState('error'); setDetail(message); setError(new Error(message))
  }

  const connect = async () => {
    if (roomRef.current) return
    if (mode !== 'disabled' && !wakeWord.trim()) {
      setState('error'); setError(new Error('请输入唤醒词模型'))
      return
    }
    try {
      setError(undefined); setState('connecting'); setDetail('正在申请会话凭据')
      setTranscripts([]); setPartialTranscript(undefined); setMetrics([]); setVadActive(false)
      const response = await fetch('/api/token', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(sessionTokenRequest(`browser-${crypto.randomUUID()}`, mode, wakeWord)) })
      if (!response.ok) throw new Error(await response.text())
      const credentials = await response.json() as { url: string; token: string; session_event_topic?: string }
      if (credentials.session_event_topic) topicRef.current = credentials.session_event_topic
      const room = new Room({ adaptiveStream: true, dynacast: true }); roomRef.current = room
      const awaitAgentRedispatch = () => {
        if (awaitingAgent.current) return
        awaitingAgent.current = true
        setState('connecting'); setDetail('Agent 已断开，正在等待自动重新调度')
        void waitForAgentParticipant(room, AGENT_REDISPATCH_TIMEOUT_MS).then(() => {
          if (roomRef.current === room) { setState('listening'); setDetail('Agent 已重新连接，麦克风正在传输') }
        }).catch(() => {
          if (roomRef.current === room) void failSession('Agent 重新连接超时，请确认 Agent Worker 正在运行后重试')
        }).finally(() => { awaitingAgent.current = false })
      }
      room.on(RoomEvent.Disconnected, () => void disconnect())
      room.on(RoomEvent.ParticipantDisconnected, participant => {
        if (disconnecting.current || !isAgentParticipant(participant)) return
        awaitAgentRedispatch()
      })
      room.on(RoomEvent.TrackSubscribed, track => { if (track.kind === Track.Kind.Audio) void attachAudio(track).catch(setError) })
      room.on(RoomEvent.TrackUnsubscribed, track => { if (track.kind === Track.Kind.Audio) for (const element of track.detach()) { audioElements.current.delete(element as HTMLAudioElement); element.remove() } })
      room.on(RoomEvent.DataReceived, (payload, _participant, _kind, topic) => {
        const event = decodeSessionEvent(payload, topic, topicRef.current); if (!event) return
        const metric = metricFromSessionEvent(event); if (metric) addMetric(metric)
        const transcript = transcriptFromSessionEvent(event)
        if (event.name === 'speech_started') setVadActive(true)
        if (event.name === 'speech_ended') setVadActive(false)
        if (transcript?.final) { setPartialTranscript(undefined); setTranscripts(previous => [...previous.slice(-39), transcript]) }
        else if (transcript) setPartialTranscript(transcript)
        if (event.name === 'speech_ended') speechEndedAtRef.current = event.timestamp
        if (event.name === 'playback_started') {
          const endToEnd = endToEndMetric(speechEndedAtRef.current, event.timestamp)
          if (endToEnd) addMetric(endToEnd)
          speechEndedAtRef.current = undefined
        }
        if (isRecoverableAgentError(event)) { setState('listening'); setDetail('Provider 暂时不可用，会话仍可继续') }
        else if (event.kind === 'error') void failSession('Agent 遇到不可恢复错误，请重新开始会话')
        else if (event.kind === 'interruption') setState('interrupted')
        else if (event.name === 'agent_state_changed' && ['thinking', 'speaking', 'listening'].includes(String(event.payload.new_state))) {
          setState(event.payload.new_state as SessionState); setDetail('')
        }
        else if (event.name === 'closed') void disconnect()
      })
      room.on(RoomEvent.Reconnecting, () => { setState('connecting'); setDetail('正在重新连接') })
      room.on(RoomEvent.Reconnected, () => {
        if ([...room.remoteParticipants.values()].some(isAgentParticipant)) {
          setState('listening'); setDetail('')
        } else {
          awaitAgentRedispatch()
        }
      })
      await room.connect(credentials.url, credentials.token); await room.startAudio()
      const track = await createLocalAudioTrack({ deviceId: microphone || undefined, ...SESSION_CAPTURE_OPTIONS })
      microphoneRef.current = track
      void startInputMeter(track).catch(() => stopInputMeter())
      await room.localParticipant.publishTrack(track, { source: Track.Source.Microphone })
      await refreshDevices(); setDetail('麦克风已发布，正在等待 Agent')
      await waitForAgentParticipant(room)
      setState('listening'); setDetail('Agent 已连接，麦克风正在传输')
    } catch (cause) { await disconnect(); setState('error'); setError(cause) }
  }

  const latest = (component: MetricComponent) => metrics.find(metric => metric.component === component)
  const tiles = [
    { component: 'eou' as const, icon: <Radio />, value: latest('eou')?.duration_ms, detail: `转写 ${formatMs(latest('eou')?.transcription_ms)}` },
    { component: 'asr' as const, icon: <Activity />, value: latest('asr')?.first_response_ms, detail: `总计 ${formatMs(latest('asr')?.duration_ms)} · 音频 ${formatMs(latest('asr')?.audio_duration_ms)}` },
    { component: 'llm' as const, icon: <BrainCircuit />, value: latest('llm')?.first_response_ms, detail: `总计 ${formatMs(latest('llm')?.duration_ms)}` },
    { component: 'tts' as const, icon: <Volume2 />, value: latest('tts')?.first_response_ms, detail: `总计 ${formatMs(latest('tts')?.duration_ms)}` },
    { component: 'end_to_end' as const, icon: <Clock3 />, value: latest('end_to_end')?.duration_ms, detail: '停说至开始播放' },
  ]
  const inputs = devices.filter(item => item.kind === 'audioinput'); const outputs = devices.filter(item => item.kind === 'audiooutput')
  return <>
    <PageHeader title="会话测试" description="通过 LiveKit AgentSession 验证完整的 ASR、LLM 与 TTS 对话链路。" />
    {Boolean(error) && <ErrorBox error={error} />}
    <div className="session-grid">
      <Panel title="会话设置">
        <div className="form-stack"><label>唤醒模式<select value={mode} onChange={event => setMode(event.target.value as WakeMode)} disabled={state !== 'idle' && state !== 'error'}><option value="disabled">无需唤醒</option><option value="continuous">唤醒后持续对话</option><option value="wake_each_turn">每轮唤醒</option></select></label><label>唤醒词<input value={wakeWord} onChange={event => setWakeWord(event.target.value)} disabled={mode === 'disabled' || (state !== 'idle' && state !== 'error')} required={mode !== 'disabled'} maxLength={260} /></label><label>麦克风<select value={microphone} onChange={event => setMicrophone(event.target.value)} disabled={state !== 'idle' && state !== 'error'}><option value="">默认麦克风</option>{inputs.map((device, index) => <option key={device.deviceId} value={device.deviceId}>{device.label || `麦克风 ${index + 1}`}</option>)}</select></label><label>扬声器<select value={speaker} onChange={event => setSpeaker(event.target.value)}><option value="">默认扬声器</option>{outputs.map((device, index) => <option key={device.deviceId} value={device.deviceId}>{device.label || `扬声器 ${index + 1}`}</option>)}</select></label></div>
      </Panel>
      <Panel className="session-status"><div className={`voice-orbit ${state}`}><div><Mic /><span>{labels[state]}</span></div></div><Badge tone={state === 'error' ? 'bad' : state === 'idle' ? 'neutral' : 'good'}>{state.toUpperCase()}</Badge><p>{detail || '开始会话后，框架事件将在此投影。'}</p><p>语音链路：{voiceHealthLabel(voiceHealth)}</p><div className="input-monitor"><div className="input-monitor-header"><span>输入音量</span><Badge tone={vadActive ? 'good' : 'neutral'}>{vadActive ? 'VAD 语音' : 'VAD 静音'}</Badge></div><div className="meter" role="progressbar" aria-label="输入音量" aria-valuemin={0} aria-valuemax={100} aria-valuenow={inputLevel}><div style={{ width: `${inputLevel}%` }} /></div><small>{state === 'idle' ? '开始会话后显示麦克风电平' : `${inputLevel}%`}</small></div>{state === 'idle' || state === 'error' ? <button className="button primary session-button" onClick={() => void connect()}><Mic />开始会话</button> : <button className="button danger-button session-button" onClick={() => void disconnect()}><PhoneOff />结束会话</button>}</Panel>
    </div>
    <Panel title="对话记录" description="只展示最终转写和 Agent 回复，临时转写不会写入对话历史。">
      <div className="chat-stream" role="log" aria-live="polite">{transcripts.length || partialTranscript ? <>{transcripts.map((entry, index) => <div className={`chat-message ${entry.role}`} key={`${entry.correlation_id || index}-${entry.timestamp || index}`}><span>{entry.role === 'assistant' ? 'Agent' : '你'}</span><p>{entry.text}</p></div>)}{partialTranscript && <div className="chat-message user partial"><span>你 · 转写中</span><p>{partialTranscript.text}</p></div>}</> : <p className="metric-empty">等待语音输入</p>}</div>
    </Panel>
    <Panel title="链路性能" description="当前会话最近 20 条框架指标">
      <div className="pipeline-metrics">{tiles.map(tile => <div className="pipeline-metric" key={tile.component}><span className="pipeline-metric-icon">{tile.icon}</span><span>{metricLabels[tile.component]}</span><strong>{formatMs(tile.value)}</strong><small>{tile.detail}</small></div>)}</div>
      <div className="pipeline-actions"><button className="button secondary" disabled={!metrics.length} onClick={() => setMetrics([])}><RotateCcw />清空指标</button></div>
      <div className="table-wrap metric-history"><table><thead><tr><th>模块</th><th>首响应</th><th>总耗时</th><th>音频时长</th><th>时间</th></tr></thead><tbody>{metrics.length ? metrics.map((metric, index) => <tr key={`${metric.component}-${metric.timestamp || index}-${index}`}><td>{metricLabels[metric.component]}</td><td>{formatMs(metric.first_response_ms)}</td><td>{formatMs(metric.duration_ms)}</td><td>{formatMs(metric.audio_duration_ms)}</td><td>{metric.timestamp ? new Date(metric.timestamp).toLocaleTimeString() : '-'}</td></tr>) : <tr><td className="metric-empty" colSpan={5}>等待会话指标</td></tr>}</tbody></table></div>
    </Panel>
  </>
}
