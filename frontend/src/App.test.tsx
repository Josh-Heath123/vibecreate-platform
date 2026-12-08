import { render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from './App.tsx'

describe('App', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('shows the heading and "Backend: ok" when the health check succeeds', async () => {
    const fetchMock = vi.fn(() =>
      Promise.resolve(Response.json({ status: 'ok', version: '0.1.0' })),
    )
    vi.stubGlobal('fetch', fetchMock)

    render(<App />)

    expect(screen.getByRole('heading', { name: 'VibeCreate' })).toBeInTheDocument()
    expect(await screen.findByText('Backend: ok')).toBeInTheDocument()
    expect(fetchMock).toHaveBeenCalledWith('/api/v1/health', expect.anything())
  })

  it('shows "Backend: unreachable" when the health check fails', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(() => Promise.reject(new TypeError('Failed to fetch'))),
    )

    render(<App />)

    expect(await screen.findByText('Backend: unreachable')).toBeInTheDocument()
  })

  it('shows "Backend: unreachable" when the health check returns an error status', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(() => Promise.resolve(new Response('Bad gateway', { status: 502 }))),
    )

    render(<App />)

    expect(await screen.findByText('Backend: unreachable')).toBeInTheDocument()
  })
})
