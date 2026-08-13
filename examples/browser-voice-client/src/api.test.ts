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

describe('benchmark API normalization', () => {
  it('lists benchmark runs', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ items: [{ run_id: 'run-1', track: 'stage', repeat: 3, status: 'completed', created_at: '2026-08-13T00:00:00Z', hardware: {}, stages: {} }] }), { status: 200, headers: { 'Content-Type': 'application/json' } })))
    await expect(api.benchmarks()).resolves.toMatchObject({ items: [{ run_id: 'run-1' }] })
  })

  it('loads a benchmark run detail', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ run_id: 'run-2', track: 'session', repeat: 1, status: 'completed', created_at: '2026-08-13T00:00:00Z', hardware: { platform: 'test' }, stages: { asr: { count: 1, ok: 1, failed: 0, first_response_ms: { p50: 100, p95: 200 } } }, tuning: {}, fixtures: {}, samples_path: 'run-2/samples.jsonl' }), { status: 200, headers: { 'Content-Type': 'application/json' } })))
    await expect(api.benchmark('run-2')).resolves.toMatchObject({ run_id: 'run-2', samples_path: 'run-2/samples.jsonl' })
  })
})
