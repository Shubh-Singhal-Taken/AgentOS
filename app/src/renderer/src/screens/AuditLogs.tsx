/**
 * Audit Logs (SCR-08): the append-only, hash-chained record of every decision and action. Admins and Auditors see
 * everything and can verify the chain; Members see the trail of their own runs. Pick a run to see its decision tree.
 */
import { useState } from 'react'
import type { ApiResult, AuditEvent, ChainCheck, Profile, Run } from '../../../shared/api'
import { AuditFilterBar, hasFilters, NO_FILTERS, type AuditFilterValues } from '../components/AuditFilterBar'
import { DecisionTree } from '../components/DecisionTree'
import { navigate } from '../components/Shell'
import { Callout } from '../components/ui'
import { NoticeView, useAction } from '../components/useAction'
import { api } from '../lib/api'
import { actorName, eventDetail, eventLabel } from '../lib/auditText'
import { formatTime, shortId } from '../lib/format'
import { usePolled } from '../lib/usePolled'

const REFRESH_MS = 5000
const RUN_CHOICES = 50
const GOAL_PREVIEW = 70
const EVENT_LIMIT = 200
const NO_EVENTS: ApiResult<AuditEvent[]> = { ok: true, data: [] }

interface AuditProps {
  profile: Profile
  profiles: Profile[]
  runId: string | null
}

function runLabel(run: Run): string {
  const goal = run.goal_text.length > GOAL_PREVIEW ? `${run.goal_text.slice(0, GOAL_PREVIEW - 1)}…` : run.goal_text
  return `${goal} (${run.status.toLowerCase().replace(/_/g, ' ')}, ${formatTime(run.created_at)})`
}

function ChainResult({ check }: { check: ChainCheck }) {
  if (check.verified) {
    return (
      <Callout tone="ok" role="status">
        Chain intact: all {check.events} events check out. Nothing was changed or removed after it was written.
      </Callout>
    )
  }
  return (
    <Callout tone="danger" role="alert">
      The chain is broken at event #{check.first_bad_seq}: an event was changed or removed after it was written.
    </Callout>
  )
}

function EventTable({ rows, profiles, showRun }: { rows: AuditEvent[]; profiles: Profile[]; showRun: boolean }) {
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>#</th>
            <th>Time</th>
            <th>Event</th>
            <th>By</th>
            {showRun && <th>Run</th>}
            <th>Details</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((event) => (
            <tr key={event.event_id}>
              <td className="num small">{event.seq}</td>
              <td className="num small">{formatTime(event.ts)}</td>
              <td>{eventLabel(event.event_type)}</td>
              <td className="small">{actorName(event.actor, profiles)}</td>
              {showRun && (
                <td>
                  {event.run_id ? (
                    <a className="cell-link mono small" href={`#audit/${event.run_id}`}>
                      {shortId(event.run_id)}
                    </a>
                  ) : (
                    <span className="small muted">–</span>
                  )}
                </td>
              )}
              <td className="small">
                <details>
                  <summary>{eventDetail(event) || 'Show payload'}</summary>
                  <pre className="output">{JSON.stringify(event.payload, null, 2)}</pre>
                  <span className="mono small muted">
                    hash {event.hash.slice(0, 12)}… · previous {event.prev_hash.slice(0, 12)}…
                  </span>
                </details>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function AuditLogs({ profile, profiles, runId }: AuditProps) {
  const seesAll = profile.role !== 'member'
  const runs = usePolled(() => api.listRuns(profile.profile_id, RUN_CHOICES), `audit-runs:${profile.profile_id}`, () => null)
  const selected = runId ?? (seesAll ? null : (runs.data?.[0]?.run_id ?? null))
  const [filters, setFilters] = useState<AuditFilterValues>(NO_FILTERS)
  const filtered = hasFilters(filters)
  const events = usePolled(
    () =>
      selected || seesAll
        ? api.auditFiltered(profile.profile_id, { ...filters, runId: selected ?? undefined, limit: EVENT_LIMIT })
        : Promise.resolve(NO_EVENTS),
    `audit:${profile.profile_id}:${selected ?? 'all'}:${JSON.stringify(filters)}`,
    () => REFRESH_MS
  )
  const [check, setCheck] = useState<ChainCheck | null>(null)
  const { busy, notice, run } = useAction(events.reload)
  const list = events.data ?? []
  const rows = selected ? list : [...list].reverse() // a run reads top-down; the whole log reads newest first

  return (
    <>
      <div className="screen-head">
        <div>
          <h1 className="screen-title">Audit Logs</h1>
          <p className="screen-sub" style={{ margin: 0 }}>
            Every decision and action, in a hash-chained log that refuses edits. Any change or deletion breaks the chain.
          </p>
        </div>
        {seesAll && (
          <button
            className="btn btn-primary"
            type="button"
            disabled={busy}
            onClick={() =>
              void run(() => api.verifyAudit(profile.profile_id), (data) => {
                setCheck(data)
                return null
              })
            }
          >
            {busy ? 'Verifying…' : 'Verify chain'}
          </button>
        )}
      </div>
      {check && <ChainResult check={check} />}
      <NoticeView notice={notice} />
      <div className="row">
        <label className="small" htmlFor="audit-run">
          Run
        </label>
        <select
          id="audit-run"
          className="input"
          style={{ flex: 1, minWidth: 0, maxWidth: 640 }}
          value={selected ?? ''}
          onChange={(event) => (event.target.value ? navigate('audit', event.target.value) : navigate('audit'))}
        >
          {seesAll && <option value="">All events (latest 200)</option>}
          {!seesAll && !selected && <option value="">No runs yet</option>}
          {(runs.data ?? []).map((r) => (
            <option key={r.run_id} value={r.run_id}>
              {runLabel(r)}
            </option>
          ))}
        </select>
        {selected && (
          <a className="btn" href={`#workspace/${selected}`}>
            Open in Workspace
          </a>
        )}
      </div>
      <AuditFilterBar filters={filters} profiles={profiles} onChange={setFilters} />
      {filtered && (selected || seesAll) && !events.loading && !events.error && (
        <p className="small muted" role="status" aria-live="polite" style={{ margin: 0 }}>
          {rows.length === EVENT_LIMIT
            ? `Showing the latest ${EVENT_LIMIT} matching events.`
            : `${rows.length} ${rows.length === 1 ? 'event matches' : 'events match'} these filters.`}
        </p>
      )}
      {events.error && (
        <Callout tone="danger" role="alert">
          {events.error}
        </Callout>
      )}
      {!seesAll && !selected && !runs.loading && (
        <Callout tone="info">Run a goal from the Command Center; its audit trail and decision tree appear here.</Callout>
      )}
      {selected && filtered && list.length > 0 && (
        <p className="small muted" style={{ margin: 0 }}>
          Clear the filters to see this run's full decision tree.
        </p>
      )}
      {selected && !filtered && list.length > 0 && (
        <section className="panel" aria-labelledby="decision-tree">
          <div className="panel-body stack">
            <h2 id="decision-tree" className="connector-title">
              Decision tree
            </h2>
            <DecisionTree events={list} profiles={profiles} />
          </div>
        </section>
      )}
      {(selected || seesAll) && !events.loading && rows.length === 0 && !events.error ? (
        filtered ? (
          <p className="small muted">No events match these filters. Use Clear filters above to see every event.</p>
        ) : (
          <p className="small muted">No events yet.</p>
        )
      ) : (
        rows.length > 0 && <EventTable rows={rows} profiles={profiles} showRun={!selected} />
      )}
    </>
  )
}
