import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { App } from './App'

afterEach(() => vi.restoreAllMocks())

describe('operations console', () => {
  it('renders provider empty state without leaking secret values', async () => {
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => {
      const path = String(input)
      const body = path.endsWith('/api/providers/schema') ? { adapters: [{ id: 'openai-transcription', capability: 'asr', label: 'OpenAI-compatible transcription', fields: [{ name: 'api_key', kind: 'secret', label: 'API key' }] }] } : { items: [] }
      return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })
    }))
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(<QueryClientProvider client={client}><MemoryRouter initialEntries={['/providers']}><App /></MemoryRouter></QueryClientProvider>)
    expect(await screen.findByText('尚未配置 ASR')).toBeInTheDocument()
    expect(screen.queryByText('[__HIDDEN__]')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '添加供应商' }))
    expect(await screen.findByPlaceholderText('https://provider.example/v1')).toBeInTheDocument()
    expect(screen.getByPlaceholderText('服务端公开的模型标识')).toBeInTheDocument()
    expect(screen.getByLabelText('API key')).toHaveAttribute('type', 'password')
  })
})
