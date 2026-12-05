/** One button's request: busy state, the outcome shown under it, and a reload of the data it changed. */
import { useState } from 'react'
import type { ApiResult } from '../../../shared/api'
import { describeError, errorMessage } from '../lib/api'
import { Callout } from './ui'

export interface Notice {
  tone: 'ok' | 'info' | 'danger'
  text: string
}

export function useAction(onChanged: () => void) {
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState<Notice | null>(null)

  async function run<T>(request: () => Promise<ApiResult<T>>, success: (data: T) => Notice | null): Promise<boolean> {
    setBusy(true)
    setNotice(null)
    try {
      const result = await request()
      if (result.ok && result.data !== undefined) {
        setNotice(success(result.data))
        return true
      }
      setNotice({ tone: 'danger', text: errorMessage(result, 'That did not work.') })
      return false
    } catch (error: unknown) {
      setNotice({ tone: 'danger', text: describeError(error) })
      return false
    } finally {
      setBusy(false)
      onChanged()
    }
  }

  return { busy, notice, run }
}

export function NoticeView({ notice }: { notice: Notice | null }) {
  if (!notice) return null
  return (
    <Callout tone={notice.tone} role={notice.tone === 'danger' ? 'alert' : 'status'}>
      {notice.text}
    </Callout>
  )
}
