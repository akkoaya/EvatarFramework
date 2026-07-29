import { describe, expect, it } from 'vitest'
import { AUDIO_CAPTURE_CONSTRAINTS } from './AudioLab'
import { decodeSessionEvent, SESSION_CAPTURE_OPTIONS } from './SessionTest'

const encoder = new TextEncoder()

describe('session browser contracts', () => {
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
})
