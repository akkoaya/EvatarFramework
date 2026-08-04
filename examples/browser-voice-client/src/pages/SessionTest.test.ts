import { describe, expect, it } from 'vitest'
import { AUDIO_CAPTURE_CONSTRAINTS } from './AudioLab'
import { AGENT_REDISPATCH_TIMEOUT_MS, audioLevelFromSamples, decodeSessionEvent, endToEndMetric, isAgentParticipant, isRecoverableAgentError, isVoicePipelineReady, metricFromSessionEvent, SESSION_CAPTURE_OPTIONS, sessionTokenRequest, transcriptFromSessionEvent, voiceHealthLabel } from './SessionTest'

const encoder = new TextEncoder()

describe('session browser contracts', () => {
  it('recognizes only LiveKit agent participant identities as ready', () => {
    expect(isAgentParticipant({ identity: 'agent-AJ_123' })).toBe(true)
    expect(isAgentParticipant({ identity: 'browser-123' })).toBe(false)
  })
  it('requires aggregate backend health before declaring the pipeline ready', () => {
    expect(isVoicePipelineReady({ status: 'ready', checked_at: '', components: {} as never })).toBe(true)
    expect(isVoicePipelineReady({ status: 'degraded', checked_at: '', components: {} as never })).toBe(false)
    expect(isVoicePipelineReady(undefined)).toBe(false)
    expect(AGENT_REDISPATCH_TIMEOUT_MS).toBe(15_000)
    expect(voiceHealthLabel({ status: 'unavailable', checked_at: '', components: {} as never })).toBe('不可用')
  })
  it('keeps recoverable provider errors distinct from fatal agent failures', () => {
    expect(isRecoverableAgentError({ version: 1, kind: 'error', name: 'agent_error', payload: { recoverable: true } })).toBe(true)
    expect(isRecoverableAgentError({ version: 1, kind: 'error', name: 'agent_error', payload: { recoverable: false } })).toBe(false)
  })
  it('decodes partial and final transcripts without admitting unrelated events', () => {
    expect(transcriptFromSessionEvent({ version: 1, kind: 'transcript', name: 'transcript_partial', payload: { text: '你', correlation_id: 'turn-1' } })).toEqual({ final: false, text: '你', role: 'user', correlation_id: 'turn-1', timestamp: undefined })
    expect(transcriptFromSessionEvent({ version: 1, kind: 'transcript', name: 'transcript_final', payload: { text: '你好' } })).toEqual({ final: true, text: '你好', role: 'user', correlation_id: undefined, timestamp: undefined })
    expect(transcriptFromSessionEvent({ version: 1, kind: 'transcript', name: 'transcript_final', timestamp: '2026-07-29T12:00:01.000Z', payload: { text: '你好，我是 Agent。', role: 'assistant' } })).toEqual({ final: true, text: '你好，我是 Agent。', role: 'assistant', correlation_id: undefined, timestamp: '2026-07-29T12:00:01.000Z' })
    expect(transcriptFromSessionEvent({ version: 1, kind: 'metric', name: 'pipeline_metric', payload: { text: 'ignored' } })).toBeUndefined()
  })
  it('decodes only versioned events on the configured topic', () => {
    const payload = encoder.encode(JSON.stringify({ version: 1, name: 'agent_state_changed', payload: { new_state: 'listening' } }))
    expect(decodeSessionEvent(payload, 'consumer.events', 'consumer.events')?.name).toBe('agent_state_changed')
    expect(decodeSessionEvent(payload, 'unrelated', 'consumer.events')).toBeUndefined()
    expect(decodeSessionEvent(encoder.encode('{'), 'consumer.events', 'consumer.events')).toBeUndefined()
    expect(decodeSessionEvent(encoder.encode(JSON.stringify({ version: 2, name: 'closed', payload: {} })), 'consumer.events', 'consumer.events')).toBeUndefined()
  })

  it('keeps browser capture processing enabled and mono', () => {
    for (const constraints of [AUDIO_CAPTURE_CONSTRAINTS, SESSION_CAPTURE_OPTIONS]) {
      expect(constraints).toMatchObject({ echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 })
    }
  })
  it('maps microphone samples to a bounded input level', () => {
    expect(audioLevelFromSamples(new Uint8Array())).toBe(0)
    expect(audioLevelFromSamples(new Uint8Array([128, 128, 128]))).toBe(0)
    expect(audioLevelFromSamples(new Uint8Array([0, 255, 0, 255]))).toBeGreaterThan(90)
    expect(audioLevelFromSamples(new Uint8Array([0, 255, 0, 255]))).toBeLessThanOrEqual(100)
  })

  it('sends wake configuration only when wake detection is enabled', () => {
    expect(sessionTokenRequest('browser-1', 'continuous', '  hey_evatar  ')).toEqual({
      identity: 'browser-1', wake_mode: 'continuous', wake_word: 'hey_evatar',
    })
    expect(sessionTokenRequest('browser-2', 'disabled', 'hey_evatar')).toEqual({
      identity: 'browser-2', wake_mode: 'disabled', wake_word: undefined,
    })
  })

  it('projects framework pipeline metrics without LiveKit types', () => {
    const event = decodeSessionEvent(encoder.encode(JSON.stringify({
      version: 1,
      kind: 'metric',
      name: 'pipeline_metric',
      timestamp: '2026-07-29T12:00:01.000Z',
      payload: { component: 'llm', duration_ms: 850, first_response_ms: 140, tokens_per_second: 22 },
    })), 'consumer.events', 'consumer.events')

    expect(event && metricFromSessionEvent(event)).toEqual({
      component: 'llm',
      duration_ms: 850,
      first_response_ms: 140,
      audio_duration_ms: undefined,
      transcription_ms: undefined,
      tokens_per_second: 22,
      timestamp: '2026-07-29T12:00:01.000Z',
    })

    const asrEvent = decodeSessionEvent(encoder.encode(JSON.stringify({
      version: 1,
      kind: 'metric',
      name: 'pipeline_metric',
      payload: { component: 'asr', duration_ms: 920, first_response_ms: 185.5, audio_duration_ms: 1400 },
    })), 'consumer.events', 'consumer.events')
    expect(asrEvent && metricFromSessionEvent(asrEvent)).toMatchObject({
      component: 'asr',
      duration_ms: 920,
      first_response_ms: 185.5,
      audio_duration_ms: 1400,
    })
  })

  it('calculates bounded end-to-end turn latency from framework timestamps', () => {
    expect(endToEndMetric('2026-07-29T12:00:00.000Z', '2026-07-29T12:00:01.250Z')).toMatchObject({
      component: 'end_to_end', duration_ms: 1250,
    })
    expect(endToEndMetric('invalid', '2026-07-29T12:00:01.250Z')).toBeUndefined()
    expect(endToEndMetric('2026-07-29T12:00:02.000Z', '2026-07-29T12:00:01.250Z')).toBeUndefined()
  })
})
