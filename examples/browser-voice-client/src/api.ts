export type Capability = 'asr' | 'llm' | 'tts'
export type FieldKind = 'text' | 'url' | 'number' | 'select' | 'secret'

export interface FieldSchema {
  name: string
  label: string
  kind: FieldKind
  required?: boolean
  placeholder?: string
  options?: Array<string | { label: string; value: string }>
  default?: string | number
}

export interface AdapterSchema {
  id: string
  capability: Capability
  label: string
  description?: string
  fields: FieldSchema[]
  supports_streaming?: boolean
}

export interface SecretState { configured: boolean; masked?: string }
export interface Provider {
  id: string
  capability: Capability
  adapter: string
  name: string
  base_url: string
  model: string
  settings: Record<string, unknown>
  secrets: Record<string, SecretState>
  enabled: boolean
  is_default: boolean
  created_at?: string
  updated_at?: string
}

export interface CapabilityState {
  capability: Capability
  configured: boolean
  default_provider_id?: string | null
  default_provider_name?: string | null
}

export interface TestResult {
  ok: boolean
  latency_ms?: number
  first_token_ms?: number
  output?: string
  error_code?: string
  message?: string
  metadata?: Record<string, unknown>
}

export type VoiceHealthStatus = 'ready' | 'degraded' | 'unavailable'
export interface VoiceHealthComponent {
  status: VoiceHealthStatus
  latency_ms?: number
  checked_at: string
  error_code?: string
}
export interface VoiceHealth {
  status: VoiceHealthStatus
  checked_at: string
  components: Record<'livekit' | 'agent_worker' | Capability, VoiceHealthComponent>
}

export interface BenchmarkMetric {
  count: number
  p50: number
  p95: number
  mean: number
  min: number
  max: number
}

export interface BenchmarkStage {
  count: number
  ok: number
  failed: number
  first_response_ms?: BenchmarkMetric | null
  duration_ms?: BenchmarkMetric | null
}

export interface BenchmarkRunSummary {
  run_id: string
  created_at: string
  track: 'stage' | 'session'
  repeat: number
  status: string
  hardware: Record<string, unknown>
  stages: Record<string, BenchmarkStage>
}

export interface BenchmarkRunDetail extends BenchmarkRunSummary {
  schema_version: number
  tuning: Record<string, unknown>
  fixtures: Record<string, unknown>
  samples_path: string
}

async function responseError(response: Response): Promise<Error> {
  let message = `Request failed (${response.status})`
  try {
    const body = await response.json() as { detail?: string | { message?: string } }
    message = typeof body.detail === 'string' ? body.detail : body.detail?.message || message
  } catch { /* retain safe status message */ }
  return new Error(message)
}

export interface ProviderInput {
  capability: Capability
  adapter: string
  name: string
  base_url: string
  model: string
  settings: Record<string, unknown>
  secrets: Record<string, string>
  enabled: boolean
  is_default?: boolean
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, init)
  if (!response.ok) throw await responseError(response)
  return response.json() as Promise<T>
}

const json = (body: unknown): RequestInit => ({
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
})

export const api = {
  schemas: () => request<{ adapters: AdapterSchema[] }>('/api/providers/schema'),
  providers: () => request<{ items: Provider[] }>('/api/providers'),
  capabilities: () => request<{ items: CapabilityState[] }>('/api/capabilities'),
  health: () => request<{ status: string; service: string }>('/health'),
  voiceHealth: () => request<VoiceHealth>('/api/voice/health'),
  benchmarks: () => request<{ items: BenchmarkRunSummary[] }>('/api/benchmarks'),
  benchmark: (runId: string) => request<BenchmarkRunDetail>(`/api/benchmarks/${encodeURIComponent(runId)}`),
  createProvider: (input: ProviderInput) => request<Provider>('/api/providers', { method: 'POST', ...json(input) }),
  updateProvider: (id: string, input: ProviderInput) => request<Provider>(`/api/providers/${id}`, { method: 'PUT', ...json(input) }),
  deleteProvider: (id: string) => request<{ deleted: boolean }>(`/api/providers/${id}`, { method: 'DELETE' }),
  setDefault: (id: string) => request<Provider>(`/api/providers/${id}/default`, { method: 'PUT' }),
  testProvider: (id: string) => request<TestResult>(`/api/providers/${id}/test`, { method: 'POST' }),
  testAsr: async (providerId: string, audio: Blob) => {
    const form = new FormData(); form.append('audio', audio, audio instanceof File ? audio.name : 'sample.webm')
    const result = await request<{ transcript: string; timing: { total_ms: number } }>(`/api/tests/asr?provider_id=${encodeURIComponent(providerId)}`, { method: 'POST', body: form })
    return { ok: true, output: result.transcript, latency_ms: result.timing.total_ms } satisfies TestResult
  },
  testLlm: async (providerId: string, system: string, user: string, signal?: AbortSignal, onToken?: (text: string) => void) => {
    const response = await fetch('/api/tests/llm', { method: 'POST', signal, ...json({ provider_id: providerId, system, user, stream: true }) })
    if (!response.ok) throw await responseError(response)
    if (!response.body) throw new Error('LLM stream is unavailable')
    const reader = response.body.getReader(); const decoder = new TextDecoder(); let buffer = ''; let output = ''; let timing: { first_token_ms?: number; total_ms?: number } = {}
    while (true) {
      const { done, value } = await reader.read(); buffer += decoder.decode(value, { stream: !done })
      const lines = buffer.split('\n'); buffer = done ? '' : lines.pop() || ''
      for (const line of lines) {
        if (!line.trim()) continue
        const event = JSON.parse(line) as { type: string; text?: string; timing?: typeof timing; error?: { message?: string } }
        if (event.type === 'token') { output += event.text || ''; onToken?.(output) }
        else if (event.type === 'done') timing = event.timing || {}
        else if (event.type === 'error') throw new Error(event.error?.message || 'LLM provider failed')
      }
      if (done) break
    }
    return { ok: true, output, first_token_ms: timing.first_token_ms, latency_ms: timing.total_ms } satisfies TestResult
  },
  testTts: async (providerId: string, text: string, signal?: AbortSignal) => {
    const response = await fetch('/api/tests/tts', { method: 'POST', signal, ...json({ provider_id: providerId, text }) })
    if (!response.ok) throw new Error(`TTS request failed (${response.status})`)
    return {
      blob: await response.blob(),
      latencyMs: Number(response.headers.get('X-Evatar-Total-Ms') || 0),
      sampleRate: response.headers.get('X-Audio-Sample-Rate'),
    }
  },
}
