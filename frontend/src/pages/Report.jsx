import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { api, dayLabel, download, fileUrl, fmtMs, session, settingsLabel } from '../api.js'
import { ErrorNote, LineChart, Modal, Ring, StatusPill, TypeBadge } from '../components/Common.jsx'
import { Download, Repeat, Sparkle, Spinner } from '../components/Icons.jsx'

function Thumb({ r }) {
  if (r.screenshot) return <img className="thumb" src={fileUrl(r.screenshot)} alt="" />
  if (r.details?.load) return <div className="thumb thumb-load"><b>{r.details.load.users}</b><small>users</small></div>
  return <div className={`thumb thumb-empty${r.status !== 'Pass' ? ' bad' : ''}`}><i /><i /></div>
}

function ResultDetail({ r, onClose, onChanged }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const obs = r.details?.observations || {}
  const load = r.details?.load
  const override = async (status) => {
    setBusy(true)
    try { onChanged(await api(`/results/${r.id}`, { method: 'PATCH', body: { status } })) } catch (e) { setError(e.message) } finally { setBusy(false) }
  }
  return (
    <Modal title={`${r.case_id} ${r.scenario}`} onClose={onClose} width={880}
      footer={<>
        <span className="muted small">{r.overridden ? `Changed by tester (robot said ${r.details?.original?.status}).` : 'Robot wrong? Check the screenshot and set the result yourself.'}</span>
        <span className="spacer" />
        {['Pass', 'Fail'].map((s) => (
          <button key={s} className={`btn ${s === 'Pass' ? 'btn-pass' : 'btn-fail'}`} disabled={busy || r.status === s} onClick={() => override(s)}>Mark as {s}</button>
        ))}
      </>}>
      <div className="detail-head">
        <StatusPill status={r.status} /><TypeBadge type={r.type} />
        <span className="muted">{[r.browser, r.screen].filter(Boolean).join(' · ')} · {fmtMs(r.duration_ms)}</span>
      </div>
      <p className={r.status === 'Pass' ? '' : 'red'}>{r.reason}</p>
      {r.screenshot && <a href={fileUrl(r.screenshot)} target="_blank" rel="noreferrer"><img className="detail-shot" src={fileUrl(r.screenshot)} alt="Final screen" /></a>}
      {load && (
        <>
          <div className="load-stats">
            <div><small>Requests</small><b>{load.total}</b></div>
            <div><small>Average</small><b>{fmtMs(load.avg_ms)}</b></div>
            <div><small>95th percentile</small><b>{fmtMs(load.p95_ms)}</b></div>
            <div><small>Error rate</small><b>{load.error_rate}%</b></div>
          </div>
          <LineChart points={load.timeline} />
          <p className="muted small">{load.url} · {load.users} users · {load.duration_s} s · {load.rps} req/s</p>
        </>
      )}
      {r.details?.actions && (
        <details className="detail-block">
          <summary>What the robot did ({['claude', 'ai'].includes(r.details.interpreter) ? `steps read by ${r.details.model || 'AI'}` : 'steps read by built-in rules'}, judged by {r.details.judge === 'checks' ? 'AI checks' : r.details.judge === 'claude' ? 'AI' : 'rules'})</summary>
          <ol>{r.details.actions.map((a, i) => <li key={i}><code>{a.action}</code> {a.description || a.target || a.selector || a.url || ''}{a.value ? <> = <code>{a.value}</code></> : null}</li>)}</ol>
        </details>
      )}
      {r.details?.check_results?.length > 0 && (
        <details className="detail-block" open={r.status !== 'Pass'}>
          <summary>Checks ({r.details.check_results.filter((c) => c.ok).length} of {r.details.check_results.length} passed)</summary>
          <ul className="check-list">{r.details.check_results.map((c, i) => (
            <li key={i} className={c.ok ? 'ok' : 'bad'}>{c.ok ? '✓' : '✗'} {c.description}{c.detail ? <span> — {c.detail}</span> : null}</li>
          ))}</ul>
        </details>
      )}
      {Object.keys(obs).length > 0 && (
        <details className="detail-block">
          <summary>Observations</summary>
          <pre>{JSON.stringify(obs, null, 2)}</pre>
        </details>
      )}
      <ErrorNote error={error} />
    </Modal>
  )
}

export default function Report() {
  const { rid } = useParams()
  const nav = useNavigate()
  const [run, setRun] = useState(null)
  const [error, setError] = useState('')
  const [filter, setFilter] = useState('All')
  const [open, setOpen] = useState(null)
  const [busy, setBusy] = useState('')

  const load = () => api(`/runs/${rid}`).then((r) => { setRun(r); session.projectId = r.project_id }).catch((e) => setError(e.message))
  useEffect(() => { load() }, [rid]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (run && ['queued', 'running'].includes(run.status)) nav(`/runs/${rid}/live`, { replace: true })
  }, [run, rid, nav])

  if (!run) return <div className="page"><ErrorNote error={error} />{!error && <Spinner />}</div>

  const m = run.metrics || {}
  const results = run.results
  const bad = results.filter((r) => r.status !== 'Pass')
  const shown = filter === 'All' ? results : filter === 'Failed' ? bad : results.filter((r) => r.status === 'Pass')
  const loadResult = results.find((r) => r.details?.load)
  const exportPdf = async () => { setBusy('pdf'); await download(`/runs/${rid}/pdf`, 'report.pdf').catch((e) => setError(e.message)); setBusy('') }
  const rerun = async () => {
    setBusy('rerun')
    try { const r = await api(`/runs/${rid}/rerun`, { method: 'POST' }); nav(`/runs/${r.id}/live`) } catch (e) { setError(e.message); setBusy('') }
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1 className="title">Test Report</h1>
          <p className="subtitle">{run.project_name} · {dayLabel(run.finished_at || run.created_at)} · {settingsLabel(run.settings)}
            {run.status !== 'done' && <span className="tag-warn"> · {run.status}</span>}</p>
        </div>
        <div className="head-actions">
          <button className="btn btn-soft" onClick={rerun} disabled={busy === 'rerun'} title="Run the same suite again (regression)"><Repeat size={16} /> Re-run</button>
          <button className="btn btn-primary" onClick={exportPdf} disabled={busy === 'pdf'}><Download size={16} /> {busy === 'pdf' ? 'Preparing…' : 'Export PDF'}</button>
        </div>
      </div>
      <ErrorNote error={error} />
      <div className="kpis">
        <div className="card kpi kpi-rate"><Ring value={run.pass_rate} size={68} stroke={7} /><div><b>{Math.round(run.pass_rate)}%</b><span>Pass rate</span></div></div>
        <div className="card kpi"><small>Total</small><b>{results.length}</b><span>test runs · {run.case_count} cases</span></div>
        <div className="card kpi"><small className="green">Passed</small><b>{run.passed}</b><span>{run.passed === results.length ? 'no issues' : 'working as expected'}</span></div>
        <div className="card kpi"><small className="red">Failed</small><b>{run.failed + run.errors}</b><span>{run.failed + run.errors ? 'needs a fix' : 'nothing to fix'}</span></div>
      </div>
      {run.summary && (
        <div className="ai-summary">
          <small><Sparkle /> AI SUMMARY</small>
          <p>{run.summary}</p>
        </div>
      )}
      {m.targets && (
        <div className="card section targets">
          <div className="row-between">
            <h3>Quality targets</h3>
            <span className={`verdict ${m.verdict === 'Go' ? 'go' : 'nogo'}`}>Release verdict: {m.verdict}</span>
          </div>
          <div className="target-grid">
            {m.targets.map((t) => (
              <div key={t.name} className={`target ${t.met ? 'met' : 'miss'}`}>
                <small>{t.name}</small><b>{t.value}</b><span>Target {t.target}</span>
              </div>
            ))}
          </div>
          <p className="muted small">Failed by severity: High {m.failed_by_severity?.High || 0} · Medium {m.failed_by_severity?.Medium || 0} · Low {m.failed_by_severity?.Low || 0}</p>
        </div>
      )}
      {loadResult && (
        <div className="card section">
          <div className="row-between"><h3>Response time under load</h3><span className="muted">{loadResult.details.load.users} users · {loadResult.details.load.duration_s} s</span></div>
          <LineChart points={loadResult.details.load.timeline} />
        </div>
      )}
      <div className="card section results">
        <div className="row-between">
          <h3>Results</h3>
          <div className="segmented small">
            {['All', 'Failed', 'Passed'].map((f) => <button key={f} className={filter === f ? 'on' : ''} onClick={() => setFilter(f)}>{f}{f === 'Failed' ? ` (${bad.length})` : ''}</button>)}
          </div>
        </div>
        {shown.map((r) => (
          <button key={r.id} className={`result-row${r.status !== 'Pass' ? ' bad' : ''}`} onClick={() => setOpen(r)}>
            <Thumb r={r} />
            <div className="grow">
              <b>{r.case_id} {r.scenario}</b>
              <span className="tags">{[r.browser, r.screen].filter(Boolean).join(' · ')}{r.overridden ? ' · changed by tester' : ''}</span>
              <p>{r.reason}</p>
            </div>
            <StatusPill status={r.status} />
          </button>
        ))}
        {!shown.length && <p className="muted">Nothing here.</p>}
      </div>
      {open && <ResultDetail r={open} onClose={() => setOpen(null)} onChanged={(nr) => { setOpen(nr); load() }} />}
    </div>
  )
}
