import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, dayLabel, rateColor, session, settingsLabel } from '../api.js'
import { Empty, ErrorNote, StatusPill } from '../components/Common.jsx'
import { Swap } from '../components/Icons.jsx'

function sentence(c) {
  const d = c.delta
  const trend = d > 0 ? `Pass rate is up ${d} points.` : d < 0 ? `Pass rate is down ${Math.abs(d)} points.` : 'Pass rate is unchanged.'
  const f = c.fixed.length
  const b = c.broke.length
  const parts = []
  parts.push(f ? `${f === 1 ? 'One test' : `${f} tests`} improved` : 'No test improved')
  parts.push(b ? `${b === 1 ? 'one test' : `${b} tests`} got worse` : 'nothing got worse')
  return `${trend} ${parts.join(' and ')}.`
}

export default function History() {
  const { pid } = useParams()
  const [project, setProject] = useState(null)
  const [runs, setRuns] = useState(null)
  const [picked, setPicked] = useState([])
  const [cmp, setCmp] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    session.projectId = pid
    api(`/projects/${pid}`).then(setProject).catch((e) => setError(e.message))
    api(`/projects/${pid}/runs`).then((rs) => {
      setRuns(rs)
      const finished = rs.filter((r) => ['done', 'stopped'].includes(r.status))
      if (finished.length >= 2) setPicked([finished[0].id, finished[1].id])
    }).catch((e) => setError(e.message))
  }, [pid])

  useEffect(() => {
    if (picked.length !== 2) { setCmp(null); return }
    api(`/runs/compare?a=${picked[0]}&b=${picked[1]}`).then(setCmp).catch((e) => setError(e.message))
  }, [picked])

  const toggle = (id) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id].slice(-2)))
  const label = (r) => dayLabel(r.created_at)

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1 className="title">History</h1>
          <p className="subtitle">{project?.name || ''} · every past run. Pick two to compare.</p>
        </div>
        <button className="btn btn-primary" disabled={picked.length !== 2}
          onClick={() => document.getElementById('compare')?.scrollIntoView({ behavior: 'smooth' })}>
          <Swap size={16} /> Compare {picked.length === 2 ? '2 runs' : 'runs'}
        </button>
      </div>
      <ErrorNote error={error} />
      {runs && runs.length === 0 && <Empty title="No runs yet">Your runs show up here so you can compare them after every change.</Empty>}
      {runs && runs.length > 0 && (
        <div className="card history">
          {runs.map((r) => {
            const live = ['queued', 'running'].includes(r.status)
            const on = picked.includes(r.id)
            return (
              <div key={r.id} className={`history-row${on ? ' on' : ''}`}>
                <input type="checkbox" checked={on} disabled={live} onChange={() => toggle(r.id)} aria-label={`Select run ${r.id}`} />
                <div className="h-meta">
                  <b>{label(r)}</b>
                  <span>{settingsLabel(r.settings)}{r.case_count ? ` · ${r.case_count} cases` : ''}{r.status !== 'done' ? ` · ${r.status}` : ''}</span>
                </div>
                <div className="h-bar"><span style={{ width: `${live ? 0 : r.pass_rate}%`, background: rateColor(r.pass_rate) }} /></div>
                <b className="h-rate">{live ? '…' : `${Math.round(r.pass_rate)}%`}</b>
                <Link className="link" to={live ? `/runs/${r.id}/live` : `/runs/${r.id}/report`}>{live ? 'Watch live' : 'Open report'}</Link>
              </div>
            )
          })}
        </div>
      )}
      {cmp && (
        <div className="card compare" id="compare">
          <div className="row-between">
            <div>
              <small className="muted caps">Comparison</small>
              <h3>{label(cmp.new)} vs {label(cmp.old)}</h3>
              <p className="muted">{sentence(cmp)}</p>
            </div>
            <div className="cmp-boxes">
              <div className="cmp fixed"><b>+{cmp.fixed.length}</b><span>Fixed</span></div>
              <div className="cmp broke"><b>{cmp.broke.length}</b><span>Broke</span></div>
              <div className="cmp same"><b>{cmp.same.length}</b><span>Same</span></div>
            </div>
          </div>
          {(cmp.fixed.length > 0 || cmp.broke.length > 0) && (
            <div className="cmp-list">
              {[...cmp.fixed.map((x) => ({ ...x, kind: 'Fixed' })), ...cmp.broke.map((x) => ({ ...x, kind: 'Broke' }))].map((x) => (
                <div key={x.case_id} className="cmp-row">
                  <span className={`cmp-kind ${x.kind.toLowerCase()}`}>{x.kind}</span>
                  <b>{x.case_id}</b> {x.scenario}
                  <span className="spacer" />
                  <StatusPill status={x.before} /> → <StatusPill status={x.status} />
                </div>
              ))}
            </div>
          )}
          {(cmp.added.length > 0 || cmp.removed.length > 0) && (
            <p className="muted small">{cmp.added.length} new and {cmp.removed.length} removed test case(s) are not counted.</p>
          )}
        </div>
      )}
    </div>
  )
}
