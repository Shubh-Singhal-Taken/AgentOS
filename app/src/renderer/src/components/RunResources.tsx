/** Execution limits of one run: what it may use against what it has used, and which limit stopped it. Token counts are
 * shown only when the AI provider reported them; nothing is estimated. */
import type { Run, RunResources } from '../../../shared/api'
import { formatTime } from '../lib/format'
import { Callout } from './ui'

const LIMIT_PREFIX = 'limit_exceeded:'
const MS_PER_SECOND = 1000
const SECONDS_PER_MINUTE = 60

type Limits = RunResources['limits']

/** "limit_exceeded:tool_calls" and "tool_calls" both name the tool-call limit. */
function limitKind(reason: string): string {
  return reason.startsWith(LIMIT_PREFIX) ? reason.slice(LIMIT_PREFIX.length) : reason
}

function formatSeconds(totalSeconds: number): string {
  const seconds = Math.max(0, Math.round(totalSeconds))
  if (seconds < SECONDS_PER_MINUTE) return `${seconds} s`
  const minutes = Math.floor(seconds / SECONDS_PER_MINUTE)
  const rest = seconds % SECONDS_PER_MINUTE
  return rest === 0 ? `${minutes} min` : `${minutes} min ${rest} s`
}

function count(value: number): string {
  return value.toLocaleString()
}

function limitHeadline(reason: string, limits: Limits | undefined): string {
  switch (limitKind(reason)) {
    case 'active_time':
      return `This run stopped because it reached its active time limit${limits ? ` of ${formatSeconds(limits.active_time_seconds)}` : ''}.`
    case 'tool_calls':
      return `This run stopped because it reached ${limits ? `its limit of ${count(limits.tool_calls)} tool calls` : 'its tool-call limit'}.`
    case 'total_tokens':
    case 'tokens': {
      const budget = limits?.total_tokens
      return `This run stopped because it used up its AI token budget${budget != null ? ` of ${count(budget)} tokens` : ''}.`
    }
    default:
      return `This run stopped because it reached an execution limit (${limitKind(reason)}).`
  }
}

/** A queued run waits for one of the limited active-run slots and starts by itself when one frees up. */
export function QueuedNotice({ run, canCancel }: { run: Run; canCancel: boolean }) {
  if (run.status !== 'QUEUED') return null
  const since = run.resources?.queue_requested_at
  return (
    <Callout tone="info" role="status">
      <b>Queued: this run is waiting for a free slot.</b>
      <span className="small">
        AgentOS runs only a limited number of runs at the same time. This one starts automatically as soon as another
        finishes; you do not need to do anything.{since ? ` Waiting since ${formatTime(since)}.` : ''}
        {canCancel ? ' You can still cancel it.' : ''}
      </span>
    </Callout>
  )
}

/** Why a resource limit stopped the run. Renders nothing while no limit was reached. */
export function RunLimitNotice({ run }: { run: Run }) {
  const reason = run.limit_reason ?? run.resources?.limit_reason ?? null
  if (!reason) return null
  return (
    <Callout tone="warn" role="status">
      <b>{limitHeadline(reason, run.resources?.limits)}</b>
      <span className="small">
        Steps that had not started were skipped and waiting approvals were withdrawn. Nothing else was run or sent.
      </span>
    </Callout>
  )
}

function tokenText(resources: RunResources): string {
  const { usage, limits } = resources
  if (!usage.token_usage_available || usage.total_tokens === null) {
    return limits.total_tokens === null
      ? 'Not reported by the provider'
      : `Not reported by the provider, so the budget of ${count(limits.total_tokens)} tokens cannot be checked`
  }
  const parts =
    usage.input_tokens !== null && usage.output_tokens !== null
      ? ` (${count(usage.input_tokens)} in, ${count(usage.output_tokens)} out)`
      : ''
  const budget = limits.total_tokens === null ? ', no budget set' : ` of ${count(limits.total_tokens)}`
  return `${count(usage.total_tokens)}${budget}${parts}`
}

function Row({ term, value }: { term: string; value: string }) {
  return (
    <div className="payload-row">
      <dt>{term}</dt>
      <dd>
        <span className="payload-value num">{value}</span>
      </dd>
    </div>
  )
}

/** Limits against usage for one run. */
export function RunResourcesPanel({ resources }: { resources: RunResources }) {
  const { usage, limits } = resources
  return (
    <section className="panel" aria-labelledby="resources-title">
      <div className="panel-body">
        <h2 id="resources-title" className="label">
          Resources used
        </h2>
        <dl className="payload">
          <Row
            term="Active time"
            value={`${formatSeconds(usage.active_time_ms / MS_PER_SECOND)} of ${formatSeconds(limits.active_time_seconds)}`}
          />
          <Row term="Tool calls" value={`${count(usage.tool_calls)} of ${count(limits.tool_calls)}`} />
          <Row term="AI tokens" value={tokenText(resources)} />
          {usage.replans > 0 && <Row term="Replans" value={count(usage.replans)} />}
        </dl>
      </div>
    </section>
  )
}
