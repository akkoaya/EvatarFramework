import { Room, RoomEvent, Track, createLocalAudioTrack, type LocalAudioTrack, type RemoteTrack } from 'livekit-client'
import { Mic, PhoneOff } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Badge, ErrorBox, PageHeader, Panel } from '../components'

type SessionState = 'idle' | 'connecting' | 'listening' | 'thinking' | 'speaking' | 'interrupted' | 'error'
interface SessionEvent { version: 1; kind?: string; name: string; payload: Record<string, unknown> }
const labels: Record<SessionState, string> = { idle: '空闲', connecting: '连接中', listening: '正在聆听', thinking: '正在思考', speaking: '正在播放', interrupted: '已打断', error: '错误' }

export function decodeSessionEvent(payload: Uint8Array, topic: string | undefined, expectedTopic: string): SessionEvent | undefined {
  if (topic !== expectedTopic) return undefined
  try {
    const event = JSON.parse(new TextDecoder().decode(payload)) as Partial<SessionEvent>
    if (event.version !== 1 || typeof event.name !== 'string' || !event.payload || typeof event.payload !== 'object') return undefined
    return event as SessionEvent
  } catch { return undefined }
}
export const SESSION_CAPTURE_OPTIONS = {
  echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1,
} as const

export function SessionTest() {
  const [state, setState] = useState<SessionState>('idle')
  const [detail, setDetail] = useState('')
  const [mode, setMode] = useState('continuous')
  const [devices, setDevices] = useState<MediaDeviceInfo[]>([])
  const [microphone, setMicrophone] = useState('')
  const [speaker, setSpeaker] = useState('')
  const [error, setError] = useState<unknown>()
  const roomRef = useRef<Room | undefined>(undefined)
  const microphoneRef = useRef<LocalAudioTrack | undefined>(undefined)
  const topicRef = useRef('evatar.framework.session.events')
  const audioElements = useRef(new Set<HTMLAudioElement>())
  const disconnecting = useRef(false)

  const refreshDevices = useCallback(async () => setDevices(await navigator.mediaDevices.enumerateDevices()), [])
  const applySpeaker = useCallback(async (element: HTMLAudioElement) => {
    const routed = element as HTMLAudioElement & { setSinkId?: (id: string) => Promise<void> }
    if (speaker && routed.setSinkId) await routed.setSinkId(speaker)
  }, [speaker])
  useEffect(() => { for (const element of audioElements.current) void applySpeaker(element).catch(setError) }, [applySpeaker])

  const disconnect = useCallback(async () => {
    if (disconnecting.current) return
    disconnecting.current = true
    microphoneRef.current?.stop(); microphoneRef.current = undefined
    const room = roomRef.current; roomRef.current = undefined
    if (room && room.state !== 'disconnected') await room.disconnect()
    for (const element of audioElements.current) element.remove()
    audioElements.current.clear(); setState('idle'); setDetail(''); disconnecting.current = false
  }, [])

  useEffect(() => {
    void refreshDevices().catch(() => undefined)
    const beforeUnload = () => { microphoneRef.current?.stop(); void roomRef.current?.disconnect() }
    window.addEventListener('beforeunload', beforeUnload)
    return () => { window.removeEventListener('beforeunload', beforeUnload); void disconnect() }
  }, [disconnect, refreshDevices])

  const attachAudio = useCallback(async (track: RemoteTrack) => {
    const element = track.attach() as HTMLAudioElement
    element.autoplay = true; element.hidden = true
    await applySpeaker(element); document.body.append(element); audioElements.current.add(element)
  }, [applySpeaker])

  const connect = async () => {
    if (roomRef.current) return
    try {
      setError(undefined); setState('connecting'); setDetail('正在申请会话凭据')
      const response = await fetch('/api/token', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ identity: `browser-${crypto.randomUUID()}`, wake_mode: mode }) })
      if (!response.ok) throw new Error(await response.text())
      const credentials = await response.json() as { url: string; token: string; session_event_topic?: string }
      if (credentials.session_event_topic) topicRef.current = credentials.session_event_topic
      const room = new Room({ adaptiveStream: true, dynacast: true }); roomRef.current = room
      room.on(RoomEvent.Disconnected, () => void disconnect())
      room.on(RoomEvent.TrackSubscribed, track => { if (track.kind === Track.Kind.Audio) void attachAudio(track).catch(setError) })
      room.on(RoomEvent.TrackUnsubscribed, track => { if (track.kind === Track.Kind.Audio) for (const element of track.detach()) { audioElements.current.delete(element as HTMLAudioElement); element.remove() } })
      room.on(RoomEvent.DataReceived, (payload, _participant, _kind, topic) => {
        const event = decodeSessionEvent(payload, topic, topicRef.current); if (!event) return
        if (event.kind === 'error') { setState('error'); setDetail('Agent 不可用') }
        else if (event.kind === 'interruption') setState('interrupted')
        else if (event.name === 'agent_state_changed' && ['thinking', 'speaking', 'listening'].includes(String(event.payload.new_state))) setState(event.payload.new_state as SessionState)
        else if (event.name === 'closed') void disconnect()
      })
      room.on(RoomEvent.Reconnecting, () => { setState('connecting'); setDetail('正在重新连接') })
      room.on(RoomEvent.Reconnected, () => { setState('listening'); setDetail('') })
      await room.connect(credentials.url, credentials.token); await room.startAudio()
      const track = await createLocalAudioTrack({ deviceId: microphone || undefined, ...SESSION_CAPTURE_OPTIONS })
      microphoneRef.current = track
      await room.localParticipant.publishTrack(track, { source: Track.Source.Microphone })
      await refreshDevices(); setState('listening'); setDetail('麦克风已发布')
    } catch (cause) { await disconnect(); setState('error'); setError(cause) }
  }
  const inputs = devices.filter(item => item.kind === 'audioinput'); const outputs = devices.filter(item => item.kind === 'audiooutput')
  return <>
    <PageHeader title="会话测试" description="通过 LiveKit AgentSession 验证完整的 ASR、LLM 与 TTS 对话链路。" />
    {Boolean(error) && <ErrorBox error={error} />}
    <div className="session-grid">
      <Panel title="会话设置">
        <div className="form-stack"><label>唤醒模式<select value={mode} onChange={event => setMode(event.target.value)} disabled={state !== 'idle' && state !== 'error'}><option value="continuous">持续对话</option><option value="wake_each_turn">每轮唤醒</option></select></label><label>麦克风<select value={microphone} onChange={event => setMicrophone(event.target.value)} disabled={state !== 'idle' && state !== 'error'}><option value="">默认麦克风</option>{inputs.map((device, index) => <option key={device.deviceId} value={device.deviceId}>{device.label || `麦克风 ${index + 1}`}</option>)}</select></label><label>扬声器<select value={speaker} onChange={event => setSpeaker(event.target.value)}><option value="">默认扬声器</option>{outputs.map((device, index) => <option key={device.deviceId} value={device.deviceId}>{device.label || `扬声器 ${index + 1}`}</option>)}</select></label></div>
      </Panel>
      <Panel className="session-status"><div className={`voice-orbit ${state}`}><div><Mic /><span>{labels[state]}</span></div></div><Badge tone={state === 'error' ? 'bad' : state === 'idle' ? 'neutral' : 'good'}>{state.toUpperCase()}</Badge><p>{detail || '开始会话后，框架事件将在此投影。'}</p>{state === 'idle' || state === 'error' ? <button className="button primary session-button" onClick={() => void connect()}><Mic />开始会话</button> : <button className="button danger-button session-button" onClick={() => void disconnect()}><PhoneOff />结束会话</button>}</Panel>
    </div>
  </>
}
