import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { BROWSERS, SIZES, api, host, session } from '../api.js'
import { ErrorNote } from '../components/Common.jsx'
import { PlayFill, TYPE_ICONS } from '../components/Icons.jsx'

const RUN_TYPES = ['Functional', 'UI', 'Security', 'Performance', 'Compatibility']
const LOADS = [50, 100, 250, 500]
const KEY = 'atr.runSettings'

function toggle(list, v) {
  return list.includes(v) ? (list.length > 1 ? list.filter((x) => x !== v) : list) : [...list, v]
}

export default function RunSettings() {
  const { pid } = useParams()
  const nav = useNavigate()
  const [project, setProject] = useState(null)
  const [s, setS] = useState(() => {
    try { return JSON.parse(localStorage.getItem(KEY)) || null } catch { return null }
  })
  const [preview, setPreview] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [quota, setQuota] = useState(null)
  useEffect(() => {
    api('/ai/check').then((d) => {
      const f = d.keys?.openrouter?.free_model_daily_requests
      setQuota({ remaining: f?.remaining, limit: f?.limit, groq: d.keys?.groq?.ok })
    }).catch(() => {})
  }, [])
  const settings = s || { types: ['Functional', 'UI', 'Security', 'Performance'], browsers: ['chrome'], sizes: ['desktop', 'mobile'], load_users: 100 }

  useEffect(() => {
    session.projectId = pid
    api(`/projects/${pid}`).then(setProject).catch((e) => setError(e.message))
  }, [pid])
  useEffect(() => {
    localStorage.setItem(KEY, JSON.stringify(settings))
    const t = setTimeout(() => {
      api(`/projects/${pid}/runs/preview`, { method: 'POST', body: settings }).then(setPreview).catch((e) => setError(e.message))
    }, 150)
    return () => clearTimeout(t)
  }, [pid, JSON.stringify(settings)]) // eslint-disable-line react-hooks/exhaustive-deps

  const update = (patch) => setS({ ...settings, ...patch })
  const start = async () => {
    setBusy(true); setError('')
    try {
      const run = await api(`/projects/${pid}/runs`, { method: 'POST', body: settings })
      nav(`/runs/${run.id}/live`)
    } catch (e) { setError(e.message); setBusy(false) }
  }

  const est = preview?.est_seconds || 0
  const estText = est < 60 ? `About ${Math.max(est, 5)} sec` : `About ${Math.round(est / 60)} min`
  const nb = settings.browsers.length
  const ns = settings.sizes.length
  return (
    <div className="page">
      <h1 className="title">Run Settings</h1>
      <p className="subtitle">{project ? `${project.name} · ${project.case_count} test cases ready` : ' '}</p>
      <div className="run-layout">
        <div className="run-main">
          <section className="card section">
            <h3>What to test</h3>
            <p className="muted">Pick one or more.</p>
            <div className="type-grid">
              {RUN_TYPES.map((t) => {
                const Icon = TYPE_ICONS[t]
                return (
                  <button key={t} className={`choice${settings.types.includes(t) ? ' on' : ''}`} onClick={() => update({ types: toggle(settings.types, t) })}>
                    <Icon size={20} /> {t === 'Performance' ? 'Load' : t}
                  </button>
                )
              })}
            </div>
          </section>
          <section className="card section">
            <h3>Browsers</h3>
            <p className="muted">The robot repeats every test in each one.{preview?.cloud_browser ? ' The cloud browser runs Chrome (Edge uses the same engine); Firefox and Safari need the laptop worker.' : ''}</p>
            <div className="chips">
              {BROWSERS.map((b) => {
                const off = preview?.cloud_browser && !['chrome', 'edge'].includes(b.key)
                return (
                  <button key={b.key} disabled={off} title={off ? 'The cloud browser is Chromium only' : ''}
                    className={`chip${settings.browsers.includes(b.key) && !off ? ' on' : ''}${off ? ' off' : ''}`}
                    onClick={() => update({ browsers: toggle(settings.browsers, b.key) })}>{b.label}</button>
                )
              })}
            </div>
          </section>
          <section className="card section">
            <h3>Screen sizes</h3>
            <p className="muted">Check the layout on each device.</p>
            <div className="chips">
              {SIZES.map((z) => (
                <button key={z.key} className={`chip${settings.sizes.includes(z.key) ? ' on' : ''}`}
                  onClick={() => update({ sizes: toggle(settings.sizes, z.key) })}>{z.label} · {z.width}</button>
              ))}
            </div>
          </section>
          <section className="card section">
            <h3>Load level</h3>
            <p className="muted">Virtual users hitting the site at once{preview?.load_case_ids?.length ? ` (used by ${preview.load_case_ids.join(', ')})` : ''}.</p>
            <div className="segmented wide">
              {LOADS.map((n) => <button key={n} className={settings.load_users === n ? 'on' : ''} onClick={() => update({ load_users: n })}>{n}</button>)}
            </div>
          </section>
        </div>
        <aside className="summary-card">
          <small>SUMMARY</small>
          <div className="big">{preview ? preview.jobs : '–'}</div>
          <p>
            test runs: {preview?.browser_cases ?? 0} cases across {nb} browser{nb > 1 ? 's' : ''} and {ns} screen size{ns > 1 ? 's' : ''}
            {preview?.load_jobs ? `, plus load at ${settings.load_users} users` : ''}.
          </p>
          <div className="sum-rows">
            <div><span>Estimated time</span><b>{preview ? estText : '–'}</b></div>
            <div><span>Site</span><b>{project ? host(project.url) : '–'}</b></div>
            <div><span>Step reader</span><b title={preview?.ai_provider}>{preview ? (preview.ai_enabled ? (preview.ai_provider || 'AI').replace(/\s*\(.*\)/, ' AI') : 'Built-in rules') : '–'}</b></div>
            {preview?.run_mode === 'cloud' && <div><span>Browser</span><b>Cloud Chrome</b></div>}
            {quota && (quota.remaining != null || quota.groq) && (
              <div><span>AI requests today</span><b title="OpenRouter free requests left today; Groq takes over when they run out">
                {quota.remaining != null ? `${quota.remaining} of ${quota.limit} left` : ''}{quota.groq ? (quota.remaining != null ? ' + Groq' : 'Groq') : ''}</b></div>
            )}
            {preview?.run_mode === 'worker' && (
              <div><span>Test worker</span><b className={preview.worker_online ? 'ok-text' : 'warn-text'}>{preview.worker_online ? `Online · ${preview.worker_name}` : 'Offline'}</b></div>
            )}
          </div>
          <ErrorNote error={error} />
          <button className="btn btn-run" onClick={start} disabled={busy || !preview?.jobs}>
            <PlayFill /> {busy ? 'Starting…' : 'Start Run'}
          </button>
          {preview?.run_mode === 'worker' && !preview.worker_online && <p className="sum-note">Start the worker on your laptop (<code>python -m app.worker</code>). You can press Start Run now; the run waits for it.</p>}
          {preview && !preview.ai_enabled && <p className="sum-note">Add OPENROUTER_API_KEY (free) or ANTHROPIC_API_KEY {preview.run_mode === 'worker' ? "to the worker's backend/.env" : 'on the server'} to let AI read any step.</p>}
        </aside>
      </div>
    </div>
  )
}
