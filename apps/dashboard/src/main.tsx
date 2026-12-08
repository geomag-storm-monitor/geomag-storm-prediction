import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource-variable/inter'
import App from './app/App'
import './styles/dashboard.css'

const container = document.getElementById('root')

if (!container) {
  throw new Error('Missing React root element')
}

createRoot(container).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
