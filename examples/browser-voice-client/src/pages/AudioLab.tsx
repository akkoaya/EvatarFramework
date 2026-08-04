import { Mic, Play, Square, Volume2 } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { ErrorBox, PageHeader, Panel } from '../components'

interface DeviceLists { inputs: MediaDeviceInfo[]; outputs: MediaDeviceInfo[] }
export const AUDIO_CAPTURE_CONSTRAINTS: MediaTrackConstraints = {
  echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1,
}

export function AudioLab() {
  const [devices, setDevices] = useState<DeviceLists>({ inputs: [], outputs: [] })
  const [inputId, setInputId] = useState('')
  const [outputId, setOutputId] = useState('')
  const [recording, setRecording] = useState(false)
  const [level, setLevel] = useState(0)
  const [elapsed, setElapsed] = useState(0)
  const [clip, setClip] = useState<{ url: string; blob: Blob; duration: number }>()
  const [error, setError] = useState<unknown>()
  const streamRef = useRef<MediaStream | undefined>(undefined)
  const recorderRef = useRef<MediaRecorder | undefined>(undefined)
  const contextRef = useRef<AudioContext | undefined>(undefined)
  const frameRef = useRef<number | undefined>(undefined)
  const timerRef = useRef<number | undefined>(undefined)
  const startedRef = useRef(0)
  const disposedRef = useRef(false)
  const audioRef = useRef<HTMLAudioElement>(null)

  const refreshDevices = useCallback(async () => {
    const all = await navigator.mediaDevices.enumerateDevices()
    setDevices({ inputs: all.filter(item => item.kind === 'audioinput'), outputs: all.filter(item => item.kind === 'audiooutput') })
  }, [])

  const stopCapture = useCallback(() => {
    if (frameRef.current !== undefined) cancelAnimationFrame(frameRef.current)
    if (timerRef.current !== undefined) window.clearInterval(timerRef.current)
    frameRef.current = undefined
    timerRef.current = undefined
    streamRef.current?.getTracks().forEach(track => track.stop())
    streamRef.current = undefined
    void contextRef.current?.close()
    contextRef.current = undefined
    setLevel(0)
  }, [])

  useEffect(() => {
    disposedRef.current = false
    void refreshDevices().catch(() => undefined)
    const listener = () => void refreshDevices()
    navigator.mediaDevices.addEventListener?.('devicechange', listener)
    return () => {
      disposedRef.current = true
      navigator.mediaDevices.removeEventListener?.('devicechange', listener)
      recorderRef.current?.state === 'recording' && recorderRef.current.stop()
      stopCapture()
    }
  }, [refreshDevices, stopCapture])
  useEffect(() => () => { if (clip) URL.revokeObjectURL(clip.url) }, [clip])

  const start = async () => {
    try {
      setError(undefined)
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { ...AUDIO_CAPTURE_CONSTRAINTS, deviceId: inputId ? { exact: inputId } : undefined } })
      streamRef.current = stream
      const context = new AudioContext()
      contextRef.current = context
      const analyser = context.createAnalyser(); analyser.fftSize = 256
      context.createMediaStreamSource(stream).connect(analyser)
      const samples = new Uint8Array(analyser.frequencyBinCount)
      const draw = () => { analyser.getByteFrequencyData(samples); setLevel(Math.min(100, samples.reduce((sum, value) => sum + value, 0) / samples.length)); frameRef.current = requestAnimationFrame(draw) }
      draw()
      const chunks: Blob[] = []
      const recorder = new MediaRecorder(stream)
      recorderRef.current = recorder
      startedRef.current = performance.now()
      recorder.ondataavailable = event => { if (event.data.size) chunks.push(event.data) }
      recorder.onstop = () => {
        if (disposedRef.current) {
          stopCapture()
          recorderRef.current = undefined
          return
        }
        const blob = new Blob(chunks, { type: recorder.mimeType || 'audio/webm' })
        const duration = performance.now() - startedRef.current
        setClip(previous => { if (previous) URL.revokeObjectURL(previous.url); return { url: URL.createObjectURL(blob), blob, duration } })
        stopCapture(); recorderRef.current = undefined; setRecording(false)
      }
      recorder.start(250); setRecording(true); setElapsed(0)
      timerRef.current = window.setInterval(() => setElapsed(performance.now() - startedRef.current), 100)
      await refreshDevices()
    } catch (cause) { stopCapture(); setRecording(false); setError(cause) }
  }
  const stop = () => recorderRef.current?.state === 'recording' && recorderRef.current.stop()
  const applySink = useCallback(async () => {
    const audio = audioRef.current as (HTMLAudioElement & { setSinkId?: (id: string) => Promise<void> }) | null
    if (audio?.setSinkId) await audio.setSinkId(outputId)
  }, [outputId])
  useEffect(() => { if (clip) void applySink().catch(setError) }, [applySink, clip])

  return <>
    <PageHeader title="音频实验室" description="检查浏览器采集、输入电平、录音及指定输出设备的播放。" />
    {Boolean(error) && <ErrorBox error={error} />}
    <div className="two-column">
      <Panel title="采集控制" description="录音仅保存在当前浏览器内存中。">
        <div className="form-stack"><label>麦克风<select value={inputId} onChange={event => setInputId(event.target.value)} disabled={recording}><option value="">默认麦克风</option>{devices.inputs.map((device, index) => <option value={device.deviceId} key={device.deviceId}>{device.label || `麦克风 ${index + 1}`}</option>)}</select></label></div>
        <div className="meter"><div style={{ width: `${level}%` }} /></div>
        <div className="record-status"><span className={recording ? 'record-dot active' : 'record-dot'} /><strong>{recording ? '正在录音' : '准备就绪'}</strong><code>{(elapsed / 1000).toFixed(1)}s</code></div>
        <button className={recording ? 'button danger-button' : 'button primary'} onClick={recording ? stop : start}>{recording ? <><Square />停止</> : <><Mic />开始录音</>}</button>
      </Panel>
      <Panel title="本地回放" description="支持时会把测试音频路由到所选扬声器。">
        <div className="form-stack"><label>扬声器<select value={outputId} onChange={event => setOutputId(event.target.value)}><option value="">默认扬声器</option>{devices.outputs.map((device, index) => <option value={device.deviceId} key={device.deviceId}>{device.label || `扬声器 ${index + 1}`}</option>)}</select></label></div>
        {clip ? <><audio ref={audioRef} controls src={clip.url} onPlay={() => void applySink().catch(setError)} /><dl className="metadata"><div><dt>格式</dt><dd>{clip.blob.type || '未知'}</dd></div><div><dt>大小</dt><dd>{(clip.blob.size / 1024).toFixed(1)} KB</dd></div><div><dt>时长</dt><dd>{(clip.duration / 1000).toFixed(1)} s</dd></div></dl><button className="button secondary" onClick={() => void audioRef.current?.play()}><Play />播放</button></> : <div className="audio-placeholder"><Volume2 /><span>完成一次录音后可在此回放</span></div>}
      </Panel>
    </div>
  </>
}
