import { afterEach, describe, expect, it, vi } from 'vitest'
import { api } from './api'

afterEach(() => vi.restoreAllMocks())

describe('model test API normalization', () => {
  it('normalizes transcription output and timing', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ transcript: 'hello', timing: { total_ms: 12.5 } }), { status: 200, headers: { 'Content-Type': 'application/json' } })))
    await expect(api.testAsr('asr-1', new Blob(['audio']))).resolves.toMatchObject({ ok: true, output: 'hello', latency_ms: 12.5 })
  })

  it('assembles streamed LLM tokens and reports timing', async () => {
    const events = '{"type":"token","text":"你"}\n{"type":"token","text":"好"}\n{"type":"done","timing":{"first_token_ms":4,"total_ms":9}}\n'
    vi.stubGlobal('fetch', vi.fn(async () => new Response(events, { status: 200, headers: { 'Content-Type': 'application/x-ndjson' } })))
    const partials: string[] = []
    await expect(api.testLlm('llm-1', '', 'hello', undefined, value => partials.push(value))).resolves.toEqual({ ok: true, output: '你好', first_token_ms: 4, latency_ms: 9 })
    expect(partials).toEqual(['你', '你好'])
  })
})
