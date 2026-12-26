import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
// Fonts are bundled with the app (the CSP allows only 'self'). Only the weights in use, Latin subsets only.
import '@fontsource/bodoni-moda/latin-400.css'
import '@fontsource/bodoni-moda/latin-ext-400.css'
import '@fontsource/bodoni-moda/latin-500.css'
import '@fontsource/bodoni-moda/latin-ext-500.css'
import '@fontsource/bodoni-moda/latin-400-italic.css'
import '@fontsource/bodoni-moda/latin-ext-400-italic.css'
import '@fontsource/schibsted-grotesk/latin-400.css'
import '@fontsource/schibsted-grotesk/latin-ext-400.css'
import '@fontsource/schibsted-grotesk/latin-500.css'
import '@fontsource/schibsted-grotesk/latin-ext-500.css'
import '@fontsource/schibsted-grotesk/latin-600.css'
import '@fontsource/schibsted-grotesk/latin-ext-600.css'
import App, { isOverlayView } from './App'
import './styles/tokens.css'
import './styles.css'
import './styles/home.css'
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
