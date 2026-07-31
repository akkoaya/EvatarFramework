import { describe, expect, it } from 'vitest'
import { AUDIO_CAPTURE_CONSTRAINTS } from './AudioLab'
import { decodeSessionEvent, endToEndMetric, isAgentParticipant, isRecoverableAgentError, metricFromSessionEvent, SESSION_CAPTURE_OPTIONS, sessionTokenRequest } from './SessionTest'

const encoder = new TextEncoder()

describe('session browser contracts', () => {
  it('recognizes only LiveKit agent participant identities as ready', () => {
    expect(isAgentParticipant({ identity: 'agent-AJ_123' })).toBe(true)
    expect(isAgentParticipant({ identity: 'browser-123' })).toBe(false)
  })
  it('keeps recoverable provider errors distinct from fatal agent failures', () => {
    expect(isRecoverableAgentError({ version: 1, kind: 'error', name: 'agent_error', payload: { recoverable: true } })).toBe(true)
    expect(isRecoverableAgentError({ version: 1, kind: 'error', name: 'agent_error', payload: { recoverable: false } })).toBe(false)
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
  })

  it('calculates bounded end-to-end turn latency from framework timestamps', () => {
    expect(endToEndMetric('2026-07-29T12:00:00.000Z', '2026-07-29T12:00:01.250Z')).toMatchObject({
      component: 'end_to_end', duration_ms: 1250,
    })
    expect(endToEndMetric('invalid', '2026-07-29T12:00:01.250Z')).toBeUndefined()
    expect(endToEndMetric('2026-07-29T12:00:02.000Z', '2026-07-29T12:00:01.250Z')).toBeUndefined()
  })
})
