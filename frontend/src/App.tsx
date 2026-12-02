import { useState, useEffect, useCallback } from 'react'
import './App.css'

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000'

interface EnrichedCase {
  case_id: string
  customer_id: string
  customer_snapshot?: Record<string, any>
  case_metadata?: Record<string, any>
  alerts_in_case?: any[]
  flagged_transactions?: any[]
  behavior_snapshot?: Record<string, any>
}

interface CaseRecord {
  flagged_count: number
  flagged_total: number
  largest_flagged: number
  groups: { group: string; count: number; total: number }[]
}

interface AgentOutput {
  case_id: string
  customer_id: string
  validation_ok: boolean
  validation_errors: string[]
  policy_decision?: {
    decision: string
    confidence: string
    reasons: string[]
    required_next_actions?: string[]
  }
  llm_justification?: Record<string, string> | null
  llm_justification_meta?: { ok?: boolean; error?: string; model?: string } | null
  risk_signals?: Record<string, any>
  behavior_signals?: Record<string, any>
  case_record?: CaseRecord
}

interface Scorecard {
  pipeline: string
  cases: number
  right_call_pct: number
  record_pass_pct: number
  missed_escalations: number
  over_escalations: number
  specificity_pct: number
  note: string
}

interface QueueItem {
  queue_id: string
  case_id: string
  decision: string
  status: string
}

const STEPS = ['Risk signals', 'Behavior signals', 'Policy engine', 'LLM justification', 'Validation']
const ACTIONS = ['CONFIRMED', 'UPGRADED_TO_SAR', 'DOWNGRADED_TO_L1', 'CLOSED_WITH_EXPLANATION']
const REASON_CODES = [
  'SAR_WARRANTED_PATTERN', 'SAR_WARRANTED_AMOUNT', 'CONFIRMED_AS_ESCALATED',
  'INSUFFICIENT_EVIDENCE', 'DOCUMENTED_EXPLANATION', 'DUPLICATE_OR_SYSTEM_ALERT', 'OTHER',
]

const money = (n: number) =>
  n.toLocaleString('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 })

function decisionClass(d?: string) {
  if (!d) return ''
  if (d === 'CLOSE_NO_ACTION') return 'dec-close'
  if (d === 'L1_REVIEW') return 'dec-l1'
  if (d === 'ESCALATE_L2') return 'dec-l2'
  return 'dec-sar'
}

function signalEntries(obj?: Record<string, any>): [string, string][] {
  if (!obj) return []
  return Object.entries(obj)
    .filter(([, v]) => typeof v === 'number' || typeof v === 'boolean' || typeof v === 'string')
    .slice(0, 8)
    .map(([k, v]) => [k.replace(/_/g, ' '), typeof v === 'number' ? String(Math.round(v * 100) / 100) : String(v)])
}

function App() {
  const [cases, setCases] = useState<EnrichedCase[]>([])
  const [selectedCase, setSelectedCase] = useState<EnrichedCase | null>(null)
  const [loading, setLoading] = useState(false)
  const [loadingCases, setLoadingCases] = useState(true)
  const [output, setOutput] = useState<AgentOutput | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [progressIdx, setProgressIdx] = useState(-1)
  const [scorecard, setScorecard] = useState<Scorecard | null>(null)
  const [queue, setQueue] = useState<QueueItem[]>([])
  const [reviewForm, setReviewForm] = useState<Record<string, { action: string; reason: string; note: string }>>({})
  const [reviewMsg, setReviewMsg] = useState<string | null>(null)

  const refreshQueue = useCallback(() => {
    fetch(`${API_BASE}/api/review-queue`)
      .then((r) => r.json())
      .then((d) => setQueue(d.pending ?? []))
      .catch(() => {})
  }, [])

  useEffect(() => {
    fetch(`${API_BASE}/api/cases?limit=8`)
      .then((res) => { if (!res.ok) throw new Error('Failed to fetch cases'); return res.json() })
      .then((data) => {
        setCases(data.cases ?? [])
        if (data.cases?.length) setSelectedCase(data.cases[0])
      })
      .catch((err) => setError(err.message))
      .finally(() => setLoadingCases(false))
    fetch(`${API_BASE}/api/scorecard`).then((r) => r.json()).then(setScorecard).catch(() => {})
    refreshQueue()
  }, [refreshQueue])

  const runAgent = async () => {
    if (!selectedCase) return
    setLoading(true); setOutput(null); setError(null); setProgressIdx(0)
    try {
      const res = await fetch(`${API_BASE}/api/run-stream`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enriched_case: selectedCase }),
      })
      if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail ?? res.statusText)
      const reader = res.body?.getReader()
      if (!reader) throw new Error('No response body')
      const decoder = new TextDecoder()
      let buffer = ''
      while (true) {
        const { done, value } = await reader.read()
        if (done) break
        buffer += decoder.decode(value, { stream: true })
        const lines = buffer.split('\n'); buffer = lines.pop() ?? ''
        for (const line of lines) {
          if (!line.startsWith('data: ')) continue
          try {
            const data = JSON.parse(line.slice(6))
            if (data.type === 'progress') setProgressIdx(Math.max(0, (data.index ?? 1) - 1))
            else if (data.type === 'done') { setOutput(data.result); setProgressIdx(STEPS.length) }
            else if (data.type === 'error') throw new Error(data.detail ?? 'Stream error')
          } catch (e) { if (e instanceof SyntaxError) continue; throw e }
        }
      }
      refreshQueue()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unknown error')
    } finally {
      setLoading(false)
    }
  }

  const submitReview = async (item: QueueItem) => {
    const form = reviewForm[item.queue_id] ?? { action: 'CONFIRMED', reason: 'CONFIRMED_AS_ESCALATED', note: '' }
    setReviewMsg(null)
    try {
      const res = await fetch(`${API_BASE}/api/review-queue/${encodeURIComponent(item.queue_id)}/review`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: form.action, reason_code: form.reason, reviewer: 'Demo Reviewer', note: form.note }),
      })
      if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail ?? res.statusText)
      setReviewMsg(`Recorded: ${item.queue_id} → ${form.action} (${form.reason})`)
      refreshQueue()
    } catch (err) {
      setReviewMsg(`Review failed: ${err instanceof Error ? err.message : 'unknown error'}`)
    }
  }

  const dec = output?.policy_decision

  return (
    <div className="app">
      <header className="topbar">
        <div>
          <h1>AML Investigation Agent</h1>
          <p className="doctrine">Deterministic policy decides · the LLM only narrates · humans keep the risk decision</p>
        </div>
        {scorecard && (
          <div className="scorecard-strip" title={scorecard.note}>
            <div className="stat"><span className="stat-v">{scorecard.right_call_pct}%</span><span className="stat-l">right-call</span></div>
            <div className="stat"><span className="stat-v">{scorecard.record_pass_pct}%</span><span className="stat-l">record-pass</span></div>
            <div className="stat"><span className="stat-v">{scorecard.missed_escalations}</span><span className="stat-l">missed esc.</span></div>
            <div className="stat"><span className="stat-v">{scorecard.over_escalations}</span><span className="stat-l">over esc.</span></div>
            <div className="stat"><span className="stat-v">{scorecard.specificity_pct}%</span><span className="stat-l">specificity</span></div>
            <div className="stat"><span className="stat-v">{scorecard.cases}</span><span className="stat-l">bench cases</span></div>
            <div className="stat pipeline"><span className="stat-l">{scorecard.pipeline}</span></div>
          </div>
        )}
      </header>

      <div className="layout">
        <aside className="panel cases-panel">
          <h2>Cases</h2>
          {loadingCases ? <p className="muted">Loading cases…</p> :
            error && !cases.length ? <p className="error">{error}</p> : (
              <div className="case-list">
                {cases.map((c) => (
                  <button key={c.case_id}
                    className={`case-card ${selectedCase?.case_id === c.case_id ? 'selected' : ''}`}
                    onClick={() => setSelectedCase(c)}>
                    <span className="case-customer">{c.customer_snapshot?.customer_type ?? 'customer'} · {c.customer_snapshot?.risk_rating ?? '?'} risk</span>
                    <span className="case-meta">
                      {c.case_metadata?.total_alerts ?? c.alerts_in_case?.length ?? 0} alerts · score {c.case_metadata?.aggregated_score ?? '—'} · {c.case_metadata?.priority ?? ''} priority
                    </span>
                    <span className="case-id">{c.case_id.slice(0, 8)}…</span>
                  </button>
                ))}
              </div>
            )}
          <button className="run-btn" onClick={runAgent} disabled={loading || !selectedCase}>
            {loading ? 'Investigating…' : 'Run investigation'}
          </button>
          {(loading || progressIdx >= 0) && output === null && (
            <ol className="steps">
              {STEPS.map((s, i) => (
                <li key={s} className={i < progressIdx ? 'done' : i === progressIdx && loading ? 'active' : ''}>
                  {i < progressIdx ? '✓' : i === progressIdx && loading ? '…' : '○'} {s}
                </li>
              ))}
            </ol>
          )}
          {error && cases.length > 0 && <p className="error"><strong>Error:</strong> {error}</p>}
        </aside>

        <main className="results">
          {!output && !loading && (
            <section className="panel empty-state">
              <h2>How an investigation runs</h2>
              <div className="flow">
                {['Risk + behavior signals', 'Policy engine decides', 'Findings record computed', 'LLM narrates (never decides)', 'Validation + audit log', 'Humans review escalations'].map((s, i, a) => (
                  <span key={s} className="flow-step">{s}{i < a.length - 1 && <span className="flow-arrow"> →</span>}</span>
                ))}
              </div>
              <p className="muted">Pick a case and run it. Every number on the result is computed from the case data — the narrative is checked against it, and escalations land in the human review queue below.</p>
            </section>
          )}

          {output && dec && (
            <>
              <section className={`decision-banner ${decisionClass(dec.decision)}`}>
                <div>
                  <span className="decision-label">Decision</span>
                  <span className="decision-value">{dec.decision.replace(/_/g, ' ')}</span>
                </div>
                <div className="decision-side">
                  <span>confidence: {dec.confidence}</span>
                  <span>validation: {output.validation_ok ? '✓ passed' : '✗ failed'}</span>
                </div>
              </section>

              <div className="grid">
                <section className="panel">
                  <h3>Why — policy reasons</h3>
                  <ul className="reasons">
                    {dec.reasons?.map((r, i) => <li key={i}>{r}</li>)}
                  </ul>
                  {dec.required_next_actions && dec.required_next_actions.length > 0 && (
                    <>
                      <h4>Required next actions</h4>
                      <ul className="reasons">{dec.required_next_actions.map((a, i) => <li key={i}>{a}</li>)}</ul>
                    </>
                  )}
                </section>

                <section className="panel">
                  <h3>Case record — flagged activity</h3>
                  {output.case_record && (
                    <>
                      <div className="record-stats">
                        <div><span className="stat-v">{output.case_record.flagged_count}</span><span className="stat-l">flagged txns</span></div>
                        <div><span className="stat-v">{money(output.case_record.flagged_total)}</span><span className="stat-l">flagged total</span></div>
                        <div><span className="stat-v">{money(output.case_record.largest_flagged)}</span><span className="stat-l">largest</span></div>
                      </div>
                      <table className="record-table">
                        <thead><tr><th>Counterparty group</th><th>Txns</th><th>Total</th></tr></thead>
                        <tbody>
                          {output.case_record.groups.map((g) => (
                            <tr key={g.group}><td>{g.group}</td><td>{g.count}</td><td>{money(g.total)}</td></tr>
                          ))}
                        </tbody>
                      </table>
                      <p className="muted small">Computed from the case's flagged transactions — never narrated.</p>
                    </>
                  )}
                </section>

                <section className="panel">
                  <h3>Signals</h3>
                  <div className="signals">
                    <div>
                      <h4>Risk</h4>
                      {signalEntries(output.risk_signals).map(([k, v]) => <div key={k} className="kv"><span>{k}</span><strong>{v}</strong></div>)}
                    </div>
                    <div>
                      <h4>Behavior</h4>
                      {signalEntries(output.behavior_signals).map(([k, v]) => <div key={k} className="kv"><span>{k}</span><strong>{v}</strong></div>)}
                    </div>
                  </div>
                </section>

                <section className="panel">
                  <h3>Justification</h3>
                  {output.llm_justification ? (
                    <div className="justification">
                      {Object.entries(output.llm_justification).map(([k, v]) => (
                        <p key={k}><strong>{k.replace(/_/g, ' ')}:</strong> {String(v)}</p>
                      ))}
                    </div>
                  ) : (
                    <p className="na-note">
                      <strong>Not generated in this deployment</strong> — no LLM is attached, so no narrative was written.
                      The decision and the record above are complete without one; when an LLM is connected, its
                      narrative is machine-checked against these figures before it is shown.
                    </p>
                  )}
                </section>
              </div>
            </>
          )}

          <section className="panel queue-panel">
            <h2>Human review queue <span className="muted">({queue.length} pending)</span></h2>
            <p className="muted small">Escalations wait here for a person. A SAR determination is a human act — it is made here, with a reason code, never by the pipeline.</p>
            {reviewMsg && <p className="review-msg">{reviewMsg}</p>}
            {queue.length === 0 ? <p className="muted">Nothing waiting. Run an investigation that escalates and it will appear here.</p> : (
              <div className="queue-list">
                {queue.map((item) => {
                  const form = reviewForm[item.queue_id] ?? { action: 'CONFIRMED', reason: 'CONFIRMED_AS_ESCALATED', note: '' }
                  const set = (patch: Partial<typeof form>) =>
                    setReviewForm((f) => ({ ...f, [item.queue_id]: { ...form, ...patch } }))
                  return (
                    <div key={item.queue_id} className="queue-item">
                      <div className="queue-head">
                        <strong>{item.queue_id.slice(0, 14)}…</strong>
                        <span className={`badge ${decisionClass(item.decision)}`}>{item.decision.replace(/_/g, ' ')}</span>
                      </div>
                      <div className="queue-form">
                        <select value={form.action} onChange={(e) => set({ action: e.target.value })}>
                          {ACTIONS.map((a) => <option key={a} value={a}>{a.replace(/_/g, ' ')}</option>)}
                        </select>
                        <select value={form.reason} onChange={(e) => set({ reason: e.target.value })}>
                          {REASON_CODES.map((r) => <option key={r} value={r}>{r.replace(/_/g, ' ')}</option>)}
                        </select>
                        <input placeholder={form.reason === 'OTHER' ? 'Note (required for OTHER)' : 'Note (optional)'}
                          value={form.note} onChange={(e) => set({ note: e.target.value })} />
                        <button onClick={() => submitReview(item)}>Record review</button>
                      </div>
                    </div>
                  )
                })}
              </div>
            )}
          </section>
        </main>
      </div>
    </div>
  )
}

export default App
