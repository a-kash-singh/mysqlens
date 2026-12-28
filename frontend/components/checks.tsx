'use client'

import { useCallback, useEffect, useState } from 'react'
import { HeartPulse, ListChecks, RefreshCw } from 'lucide-react'

type Issue = { table?: string; setting?: string; severity: string; issue: string; recommendation: string }
type Health = {
  health_score: number | null
  checks: Record<string, { status: string; issues: Issue[]; error?: string }>
}
type IndexAdvice = {
  table?: string
  index?: string
  query?: string
  size_mb?: number | null
  executions?: number
  avg_rows_examined?: number
  recommendation: string
  sql?: string
}
type Indexes = { unused: IndexAdvice[]; redundant: IndexAdvice[]; missing: IndexAdvice[] }

const card = 'bg-white dark:bg-slate-800 rounded-xl shadow-lg p-6 mb-6'
const errorBox = 'rounded-lg bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-200 px-4 py-3 text-sm'
const severityColor: Record<string, string> = {
  high: 'bg-red-100 text-red-800',
  medium: 'bg-amber-100 text-amber-800',
  low: 'bg-slate-200 text-slate-700',
}

async function load(url: string) {
  const res = await fetch(url)
  const body = await res.json()
  // A failed health scan still has the results of the checks that worked.
  if (!body.data) throw new Error(body.message || `HTTP ${res.status}`)
  return body.data
}

function scoreColor(score: number) {
  return score >= 80 ? 'text-green-600' : score >= 50 ? 'text-amber-600' : 'text-red-600'
}

function Advice({ title, items }: { title: string; items: IndexAdvice[] }) {
  return (
    <div className="mt-5">
      <h3 className="font-semibold">{title} ({items.length})</h3>
      {items.length === 0 && <p className="text-sm text-slate-500 mt-1">None found.</p>}
      <ul className="divide-y dark:divide-slate-700">
        {items.map((item) => (
          <li key={item.sql || item.query} className="py-3 text-sm">
            <p>{item.recommendation}</p>
            {item.query && (
              <p className="text-slate-500 mt-1">
                {item.executions?.toLocaleString()} runs, {item.avg_rows_examined?.toLocaleString()} rows read each time
              </p>
            )}
            <code className="block mt-2 px-3 py-2 rounded bg-slate-100 dark:bg-slate-900 overflow-x-auto whitespace-pre">
              {item.sql || item.query}
            </code>
          </li>
        ))}
      </ul>
    </div>
  )
}

export function Checks({ apiUrl }: { apiUrl: string }) {
  const [health, setHealth] = useState<Health | null>(null)
  const [indexes, setIndexes] = useState<Indexes | null>(null)
  const [errors, setErrors] = useState<{ health?: string; indexes?: string }>({})
  const [loading, setLoading] = useState(false)

  const run = useCallback(async () => {
    setLoading(true)
    const [healthResult, indexResult] = await Promise.allSettled([
      load(`${apiUrl}/api/health/scan`),
      load(`${apiUrl}/api/analysis/indexes/full`),
    ])
    setHealth(healthResult.status === 'fulfilled' ? healthResult.value : null)
    setIndexes(indexResult.status === 'fulfilled' ? indexResult.value : null)
    setErrors({
      health: healthResult.status === 'rejected' ? String(healthResult.reason.message) : undefined,
      indexes: indexResult.status === 'rejected' ? String(indexResult.reason.message) : undefined,
    })
    setLoading(false)
  }, [apiUrl])

  useEffect(() => {
    run()
  }, [run])

  // Index problems have their own section below.
  const otherChecks = Object.entries(health?.checks ?? {}).filter(([name]) => name !== 'indexes')
  const issues = otherChecks.flatMap(([, check]) => check.issues)
  const failed = otherChecks.filter(([, check]) => check.status === 'error')

  return (
    <>
      <section className={card}>
        <div className="flex items-center justify-between mb-4">
          <h2 className="text-xl font-semibold flex items-center gap-2">
            <HeartPulse className="w-5 h-5" />
            Health
          </h2>
          <button
            onClick={run}
            disabled={loading}
            className="flex items-center gap-2 px-3 py-1 rounded-lg border dark:border-slate-600 text-sm disabled:opacity-50"
          >
            <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
            {loading ? 'Checking...' : 'Check again'}
          </button>
        </div>
        {errors.health && <p className={errorBox}>Health scan failed: {errors.health}</p>}
        {health && (
          <>
            {health.health_score === null ? (
              <p className="text-slate-600 dark:text-slate-400">No score, because some checks failed.</p>
            ) : (
              <p>
                <span className={`text-3xl font-bold ${scoreColor(health.health_score)}`}>{health.health_score}</span>
                <span className="text-slate-500"> / 100, index problems included</span>
              </p>
            )}
            {failed.map(([name, check]) => (
              <p key={name} className={`${errorBox} mt-3`}>Check of {name} failed: {check.error}</p>
            ))}
            <ul className="mt-3 divide-y dark:divide-slate-700">
              {issues.map((issue) => (
                <li key={`${issue.table || issue.setting} ${issue.issue}`} className="py-3 text-sm">
                  <span className={`px-2 py-0.5 rounded-full text-xs font-medium mr-2 ${severityColor[issue.severity]}`}>
                    {issue.severity}
                  </span>
                  <strong>{issue.table || issue.setting}</strong>: {issue.issue}
                  <p className="text-slate-600 dark:text-slate-400 mt-1">{issue.recommendation}</p>
                </li>
              ))}
            </ul>
            {issues.length === 0 && failed.length === 0 && (
              <p className="text-sm text-slate-500 mt-2">No table or configuration problems found.</p>
            )}
          </>
        )}
      </section>

      <section className={card}>
        <h2 className="text-xl font-semibold flex items-center gap-2">
          <ListChecks className="w-5 h-5" />
          Indexes
        </h2>
        {errors.indexes && <p className={`${errorBox} mt-4`}>Index checks failed: {errors.indexes}</p>}
        {indexes && (
          <>
            <Advice title="Redundant" items={indexes.redundant} />
            <Advice title="Unused" items={indexes.unused} />
            <Advice title="Queries without an index" items={indexes.missing} />
          </>
        )}
      </section>
    </>
  )
}
