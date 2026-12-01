import type { AgentOsBridge } from '../../shared/api'

declare global {
  interface Window {
    agentos: AgentOsBridge
  }
}

export {}
