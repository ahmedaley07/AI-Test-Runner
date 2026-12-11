import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api, fileUrl, fmtMs, session } from '../api.js'
import { ErrorNote, LineChart } from '../components/Common.jsx'
import { Fail, Pass, Spinner, Warn } from '../components/Icons.jsx'

const ACTIVE = ['queued', 'running']

function WaitingForWorker({ d }) {
  if (d.run_mode !== 'worker') return <div className="frame-wait"><Spinner size={28} /><span className="muted">Starting…</span></div>
  return (
    <div className="worker-wait">
      <Spinner size={28} />
      {d.worker_online ? (
        <><h3>Worker found: {d.worker_name}</h3><p className="muted">{d.worker_busy ? `It is finishing run #${d.worker_busy} first.` : 'Starting the browser…'}</p></>
      ) : (
        <>
          <h3>Waiting for the test worker</h3>
          <p className="muted">The website is hosted on Vercel, which cannot run a browser. Start the worker on your laptop and this run begins automatically:</p>
          <pre>cd backend{'\n'}python -m app.worker</pre>
          <p className="muted small">The worker needs the same DATABASE_URL as the live site in backend/.env. See README → Live deployment.</p>
        </>
      )}
    </div>
  )
}

export default function LiveRun() {
  const { rid } = useParams()
  const nav = useNavigate()
  const [d, setD] = useState(null)
  const [error, setError] = useState('')
  const [stopping, setStopping] = useState(false)
  const timer = useRef(null)
  const driving = useRef(false)
  const [driveError, setDriveError] = useState('')

  // cloud mode: this page runs the tests by asking the server for one test at a time
  const drive = async () => {
    if (driving.current) return
    driving.current = true
    let failures = 0
    try {
      for (;;) {
        let res
        try {
          res = await api(`/runs/${rid}/advance`, { method: 'POST' })
          failures = 0
          setDriveError('')
        } catch (e) {
          failures += 1
          setDriveError(`${e.message} — retrying…`)
          if (failures >= 4) { setDriveError(e.message); break }
          await new Promise((r) => setTimeout(r, 3000))
          continue
        }
        if (res.status === 'busy') { await new Promise((r) => setTimeout(r, 3000)); continue }
        if (!ACTIVE.includes(res.status)) break
      }
    } finally {
      driving.current = false
    }
  }

  useEffect(() => {
    let alive = true
    const tick = async () => {
      try {
        const data = await api(`/runs/${rid}/live`)
        if (!alive) return
        setD(data)
        session.projectId = data.project_id
        if (data.run_mode === 'cloud' && ACTIVE.includes(data.status)) drive()
        if (ACTIVE.includes(data.status)) timer.current = setTimeout(tick, 1000)
        else timer.current = setTimeout(() => alive && nav(`/runs/${rid}/report`), 1800)
      } catch (e) {
        setError(e.message)
        timer.current = setTimeout(tick, 3000)
      }
    }
    tick()
    return () => { alive = false; clearTimeout(timer.current) }
  }, [rid, nav])

  const stop = async () => {
    setStopping(true)
    await api(`/runs/${rid}/stop`, { method: 'POST' }).catch((e) => setError(e.message))
  }
  if (!d) return <div className="page"><Spinner /></div>

  const cur = d.current
  const active = ACTIVE.includes(d.status)
  const left = Math.max(d.total - d.done, 0)
  const pct = d.total ? (d.done / d.total) * 100 : 0
  const recent = d.results.slice(-5)
  const isLoad = cur?.kind === 'load'
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <div className={`live-tag${active ? '' : ' off'}`}><i />{active ? 'LIVE' : d.status === 'done' ? 'FINISHED' : d.status.toUpperCase()}</div>
          <h1 className="title">{active ? 'Running tests' : 'Run finished'}</h1>
          <p className="subtitle">{[d.project_name, cur?.browser, cur?.screen && `${cur.screen}`].filter(Boolean).join(' · ')}</p>
        </div>
        {active ? (
          <button className="btn btn-stop" onClick={stop} disabled={stopping}>{stopping ? 'Stopping…' : 'Stop Run'}</button>
        ) : (
          <Link className="btn btn-primary" to={`/runs/${rid}/report`}>Open report</Link>
        )}
      </div>
      <ErrorNote error={error || driveError || d.error} />
      {d.run_mode === 'cloud' && active && <p className="muted small keep-open">Tests run in a cloud Chrome while this page is open. Keep it open until the run finishes.</p>}
      <div className="live-layout">
        <div className="live-main">
          <div className="card browser-frame">
            <div className="browser-bar">
              <span className="dots"><i /><i /><i /></span>
              <div className="url">{(cur?.url || '').replace(/^https?:\/\//, '') || 'waiting…'}</div>
            </div>
            <div className="browser-view">
              {isLoad ? (
                <div className="load-view">
                  <div className="load-stats">
                    <div><small>Users</small><b>{d.load?.timeline?.at(-1)?.users ?? 0}</b></div>
                    <div><small>Requests / s</small><b>{d.load?.timeline?.at(-1)?.rps ?? 0}</b></div>
                    <div><small>Avg response</small><b>{fmtMs(d.load?.timeline?.at(-1)?.avg_ms)}</b></div>
                    <div><small>Errors</small><b>{d.load?.timeline?.reduce((a, p) => a + p.errors, 0) ?? 0}</b></div>
                  </div>
                  <LineChart points={d.load?.timeline} />
                  <p className="muted small">Response time per second (blue) and active users (dashed). No browser is used: the load engine sends plain requests.</p>
                </div>
              ) : d.status === 'queued' ? (
                <WaitingForWorker d={d} />
              ) : d.frame ? (
                <img src={`${fileUrl(d.frame)}?v=${d.frame_version}`} alt="What the robot sees right now" />
              ) : (
                <div className="frame-wait"><Spinner size={28} /><span className="muted">Opening the browser…</span></div>
              )}
            </div>
          </div>
          <div className="card progress-card">
            <div className="row-between"><b>Progress</b><span className="muted">{d.done} of {d.total}</span></div>
            <div className="bar"><span style={{ width: `${pct}%` }} /></div>
          </div>
        </div>
        <aside className="live-side">
          <div className="stat-row">
            <div className="card stat"><small className="green">PASS</small><b>{d.passed}</b></div>
            <div className="card stat"><small className="red">FAIL</small><b>{d.failed + d.errors}</b></div>
            <div className="card stat"><small>LEFT</small><b>{left}</b></div>
          </div>
          {cur ? (
            <div className="now-card">
              <small>NOW RUNNING · {cur.case_id}</small>
              <h3>{cur.scenario}</h3>
              <p><i />{cur.step_total ? `Step ${cur.step_no} of ${cur.step_total}: ` : ''}{cur.step}</p>
            </div>
          ) : (
            <div className="now-card"><small>{active ? 'STARTING' : 'DONE'}</small><h3>{active ? 'Getting ready…' : `${d.passed} of ${d.total} passed`}</h3></div>
          )}
          <div className="card recent">
            {recent.map((r) => (
              <div key={r.id} className="recent-row">
                {r.status === 'Pass' ? <Pass /> : r.status === 'Fail' ? <Fail /> : <Warn />}
                <span className="grow">{r.case_id} {r.scenario}<small>{[r.browser, r.screen].filter(Boolean).join(' · ')}</small></span>
                <span className="muted">{fmtMs(r.duration_ms)}</span>
              </div>
            ))}
            {cur && (
              <div className="recent-row running">
                <span className="ring-dot" />
                <b className="grow">{cur.case_id} {cur.scenario}</b>
                <span className="blue">Running</span>
              </div>
            )}
            {!recent.length && !cur && <p className="muted small">Results appear here as each test finishes.</p>}
          </div>
        </aside>
      </div>
    </div>
  )
}
