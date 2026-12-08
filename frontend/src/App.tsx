import { useEffect, useState } from 'react'

type BackendStatus = 'checking' | 'ok' | 'unreachable'

async function fetchBackendStatus(signal: AbortSignal): Promise<BackendStatus> {
  try {
    const response = await fetch('/api/v1/health', { signal })
    if (!response.ok) {
      return 'unreachable'
    }
    const body = (await response.json()) as { status?: unknown }
    return body.status === 'ok' ? 'ok' : 'unreachable'
  } catch {
    return 'unreachable'
  }
}

export default function App() {
  const [status, setStatus] = useState<BackendStatus>('checking')

  useEffect(() => {
    const controller = new AbortController()
    void fetchBackendStatus(controller.signal).then((result) => {
      if (!controller.signal.aborted) {
        setStatus(result)
      }
    })
    return () => {
      controller.abort()
    }
  }, [])

  return (
    <main>
      <h1>VibeCreate</h1>
      <p>Backend: {status}</p>
    </main>
  )
}
