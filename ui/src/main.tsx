import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { Providers } from './app/providers'
import App from './App.tsx'
import { AuthGate } from './features/auth/AuthGate'
import './index.css'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Providers>
      <AuthGate>
        <App />
      </AuthGate>
    </Providers>
  </StrictMode>,
)