/**
 * Routes launches to the right window. A launch can arrive before the app is ready (a second `agentos --overlay`
 * while the backend is still starting); those requests are queued and replayed once, in order, when it is ready.
 */
import { wantsOverlay } from './overlay'

export type LaunchTarget = 'overlay' | 'main'

export interface LaunchActions {
  showMain: () => void
  toggleOverlay: () => void
}

export interface Launcher {
  request: (target: LaunchTarget) => void
  ready: (actions: LaunchActions) => void
}

export function launchTarget(argv: readonly string[]): LaunchTarget {
  return wantsOverlay(argv) ? 'overlay' : 'main'
}

function perform(actions: LaunchActions, target: LaunchTarget): void {
  if (target === 'overlay') actions.toggleOverlay()
  else actions.showMain()
}

export function createLauncher(): Launcher {
  let actions: LaunchActions | null = null
  const pending: LaunchTarget[] = []
  return {
    request: (target) => {
      if (actions) perform(actions, target)
      else if (!pending.includes(target)) pending.push(target)
    },
    ready: (next) => {
      actions = next
      for (const target of pending.splice(0)) perform(next, target)
    }
  }
}
