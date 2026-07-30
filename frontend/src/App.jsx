import { useEffect, useState } from 'react'
import { checkHealth } from './api/client'
import './App.css'

function App() {
  const [status, setStatus] = useState('checking...')

  useEffect(() => {
    checkHealth()
      .then(() => setStatus('connected'))
      .catch(() => setStatus('backend unreachable'))
  }, [])

  return (
    <section id="center">
      <h1>AI-Enhanced Business Intelligence System</h1>
      <p>Backend status: {status}</p>
    </section>
  )
}

export default App
