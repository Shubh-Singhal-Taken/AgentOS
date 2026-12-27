/**
 * Watches the profile's morning brief and raises a notification when a scheduled brief is prepared while the app is
 * open. Briefs that existed before the app loaded, and briefs prepared by hand, do not notify.
 */
import { useEffect, useRef } from 'react'
import type { Profile } from '../../../../shared/api'
import { api } from '../../lib/api'
import { usePolled } from '../../lib/usePolled'
import { notifyText, notifyTitle } from './brief'

export const BRIEF_WATCH_MS = 60_000

/** No brief has been read yet: the first answer sets what was already there. */
const UNREAD = Symbol('unread')

export function useBriefWatch(profile: Profile, pollMs: number = BRIEF_WATCH_MS): void {
  const seen = useRef<string | null | typeof UNREAD>(UNREAD)
  const brief = usePolled(() => api.brief(profile.profile_id), `brief-watch:${profile.profile_id}`, () => pollMs)

  useEffect(() => {
    const data = brief.data
    if (!data) return
    const last = data.last
    const at = last?.at ?? null
    if (seen.current === UNREAD) {
      // A brief still being prepared when the app opened will finish while it is open, so it is not "already there".
      seen.current = last?.outcome === 'preparing' ? null : at
      return
    }
    if (!last || last.outcome === 'preparing' || at === seen.current) return
    seen.current = at
    if (last.trigger === 'schedule') void api.notify(notifyTitle(last), notifyText(last))
  }, [brief.data])
}
