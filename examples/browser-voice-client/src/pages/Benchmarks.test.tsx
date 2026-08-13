import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { Benchmarks } from './Benchmarks'

afterEach(() => vi.restoreAllMocks())

const run = {
  run_id: 'run-1',
  track: 'stage',
  repeat: 2,
  status: 'completed',
  created_at: '2026-08-13T00:00:00Z',
  hardware: { platform: 'test', cpu: 'test', cores: 2, memory_gb: 16, gpu: null, python: '3.11', framework: '0.1.0', providers: { asr: 'a', llm: 'b', tts: 'c' } },
  stages: {
    asr: { count: 2, ok: 2, failed: 0, first_response_ms: { count: 2, p50: 120, p95: 180, mean: 130, min: 100, max: 200 } },
    llm: { count: 2, ok: 2, failed: 0, first_response_ms: { count: 2, p50: 220, p95: 280, mean: 240, min: 200, max: 300 } },
    tts: { count: 2, ok: 2, failed: 0, first_response_ms: { count: 2, p50: 320, p95: 380, mean: 340, min: 300, max: 400 } },
    end_to_end: { count: 2, ok: 2, failed: 0, duration_ms: { count: 2, p50: 1200, p95: 1500, mean: 1300, min: 1100, max: 1600 } },
  },
}

describe('benchmarks page', () => {
  it('renders run list and stage latency tiles', async () => {
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => {
      const path = String(input)
      const body = path.includes('/api/benchmarks/')
        ? run
        : { items: [run] }
      return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })
    }))
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(<QueryClientProvider client={client}><MemoryRouter initialEntries={['/benchmarks']}><Benchmarks /></MemoryRouter></QueryClientProvider>)
    expect(await screen.findByText('run-1')).toBeInTheDocument()
    expect((await screen.findAllByText('ASR 首字')).length).toBeGreaterThan(0)
    expect(screen.getAllByText('180 ms').length).toBeGreaterThan(0)
  })
})
