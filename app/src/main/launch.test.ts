/** Launch routing: early requests are queued until the app is ready, then replayed once each. */
import { describe, expect, it, vi } from 'vitest'

vi.mock('electron', () => ({
  BrowserWindow: class {},
  globalShortcut: { register: vi.fn(() => true) },
  screen: {},
  app: { isPackaged: false },
  shell: {}
}))

import { createLauncher, launchTarget } from './launch'

function actions() {
  return { showMain: vi.fn(), toggleOverlay: vi.fn() }
}

describe('launchTarget', () => {
  it('routes --overlay to the overlay and everything else to the main window', () => {
    expect(launchTarget(['agentos', '--overlay'])).toBe('overlay')
    expect(launchTarget(['agentos'])).toBe('main')
    expect(launchTarget(['agentos', 'some-file.txt'])).toBe('main')
  })
})

describe('createLauncher', () => {
  it('acts immediately once ready', () => {
    const launcher = createLauncher()
    const ready = actions()
    launcher.ready(ready)

    launcher.request('overlay')
    launcher.request('main')

    expect(ready.toggleOverlay).toHaveBeenCalledTimes(1)
    expect(ready.showMain).toHaveBeenCalledTimes(1)
  })

  it('queues requests that arrive during startup and replays each once, in order', () => {
    const launcher = createLauncher()
    const order: string[] = []
    launcher.request('overlay')
    launcher.request('main')
    launcher.request('overlay')

    launcher.ready({ showMain: () => order.push('main'), toggleOverlay: () => order.push('overlay') })

    expect(order).toEqual(['overlay', 'main'])
  })

  it('does not replay the queue twice', () => {
    const launcher = createLauncher()
    launcher.request('main')
    const first = actions()
    launcher.ready(first)
    const second = actions()
    launcher.ready(second)

    expect(first.showMain).toHaveBeenCalledTimes(1)
    expect(second.showMain).not.toHaveBeenCalled()
  })
})
