import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import App, { isOverlayView } from './App'
import './styles.css'
import './styles/overlay.css'

// The overlay window is transparent; its stylesheet keys off this attribute.
if (isOverlayView()) document.documentElement.dataset.view = 'overlay'

const container = document.getElementById('root')
if (!container) throw new Error('Missing #root element')

createRoot(container).render(
  <StrictMode>
    <App />
  </StrictMode>
)
