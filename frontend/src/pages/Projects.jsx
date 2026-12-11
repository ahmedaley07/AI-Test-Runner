import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, host, session, timeAgo } from '../api.js'
import { ErrorNote, Modal, Ring } from '../components/Common.jsx'
import { More, PROJECT_ICONS, Plus, Search } from '../components/Icons.jsx'

const EMPTY = { name: '', url: 'https://', icon: 'globe', test_email: '', test_password: '', reset_url: '' }

export function ProjectForm({ initial, onClose, onSaved, onDeleted }) {
  const editing = Boolean(initial?.id)
  const [f, setF] = useState(editing ? { ...EMPTY, ...initial, test_password: '', reset_url: initial.reset_url || '', test_email: initial.test_email || '' } : EMPTY)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value })

  const save = async (e) => {
    e?.preventDefault()
    setBusy(true); setError('')
    try {
      const body = { name: f.name, url: f.url, icon: f.icon, test_email: f.test_email || null,
        test_password: f.test_password || null, reset_url: f.reset_url || null }
      const p = editing ? await api(`/projects/${initial.id}`, { method: 'PATCH', body })
        : await api('/projects', { method: 'POST', body })
      onSaved(p)
    } catch (err) { setError(err.message) } finally { setBusy(false) }
  }
  const remove = async () => {
    if (!window.confirm(`Delete "${initial.name}" with all its test cases and runs? This cannot be undone.`)) return
    await api(`/projects/${initial.id}`, { method: 'DELETE' })
    onDeleted(initial.id)
  }
  return (
    <Modal title={editing ? 'Edit website' : 'Add website'} onClose={onClose}
      footer={<>
        {editing && <button className="btn btn-danger-text" onClick={remove}>Delete website</button>}
        <span className="spacer" />
        <button className="btn btn-soft" onClick={onClose}>Cancel</button>
        <button className="btn btn-primary" onClick={save} disabled={busy}>{busy ? 'Saving…' : editing ? 'Save' : 'Add Website'}</button>
      </>}>
      <form onSubmit={save} className="form-grid">
        <label className="field"><span>Name</span><input value={f.name} onChange={set('name')} placeholder="Online Store" autoFocus required /></label>
        <label className="field"><span>Website URL</span><input value={f.url} onChange={set('url')} placeholder="https://shop.example.com" required /></label>
        <div className="field"><span>Icon</span>
          <div className="icon-pick">
            {Object.entries(PROJECT_ICONS).map(([k, Icon]) => (
              <button type="button" key={k} className={`tile-icon${f.icon === k ? ' on' : ''}`} onClick={() => setF({ ...f, icon: k })}><Icon /></button>
            ))}
          </div>
        </div>
        <div className="form-section">
          <b>Test account <span className="muted">(optional)</span></b>
          <p className="muted small">A test login on the site. The robot types it where steps say "valid email and password". Never use a real password.</p>
        </div>
        <label className="field"><span>Test email</span><input value={f.test_email} onChange={set('test_email')} placeholder="tester@example.com" /></label>
        <label className="field"><span>Test password</span><input type="password" value={f.test_password} onChange={set('test_password')} placeholder={editing && initial.has_test_password ? 'Saved — leave empty to keep' : 'Test password'} /></label>
        <label className="field full"><span>Reset URL <span className="muted">(optional)</span></span>
          <input value={f.reset_url} onChange={set('reset_url')} placeholder="Called before every test case, e.g. https://site/test/reset" /></label>
        <ErrorNote error={error} />
        <button hidden />
      </form>
      <p className="muted small">Only test websites you own or have permission to test.</p>
    </Modal>
  )
}

export default function Projects() {
  const nav = useNavigate()
  const [projects, setProjects] = useState(null)
  const [q, setQ] = useState('')
  const [form, setForm] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => { api('/projects').then(setProjects).catch((e) => setError(e.message)) }, [])

  const open = (p) => { session.projectId = p.id; nav(`/projects/${p.id}/cases`) }
  const shown = (projects || []).filter((p) => `${p.name} ${p.url}`.toLowerCase().includes(q.toLowerCase()))

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1 className="title">Projects</h1>
          <p className="subtitle">The websites your robot tests.</p>
        </div>
        <div className="head-actions">
          <label className="search"><Search size={16} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search" /></label>
          <button className="btn btn-primary" onClick={() => setForm({})}><Plus size={16} /> Add Website</button>
        </div>
      </div>
      <ErrorNote error={error} />
      <div className="project-grid">
        {shown.map((p) => {
          const Icon = PROJECT_ICONS[p.icon] || PROJECT_ICONS.globe
          return (
            <div key={p.id} className="project-card card" onClick={() => open(p)} role="button" tabIndex={0}
              onKeyDown={(e) => e.key === 'Enter' && open(p)}>
              <div className="pc-top">
                <span className="tile-icon"><Icon /></span>
                <div className="pc-right">
                  <button className="icon-btn ghost" aria-label="Edit website" onClick={(e) => { e.stopPropagation(); setForm(p) }}><More /></button>
                  <Ring value={p.last_pass_rate} size={52} stroke={5} label={p.last_pass_rate == null ? '–' : Math.round(p.last_pass_rate)} />
                </div>
              </div>
              <h3>{p.name}</h3>
              <a className="link" href={p.url} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()}>{host(p.url)}</a>
              <div className="pc-foot">
                <span>{p.case_count} test case{p.case_count === 1 ? '' : 's'}</span>
                <span>{p.last_run_at ? `Ran ${timeAgo(p.last_run_at)}` : 'Not run yet'}</span>
              </div>
            </div>
          )
        })}
        {projects && (
          <button className="project-add" onClick={() => setForm({})}>
            <span className="plus-circle"><Plus /></span>
            Add a website
          </button>
        )}
      </div>
      {form && (
        <ProjectForm initial={form} onClose={() => setForm(null)}
          onSaved={(p) => {
            setProjects((list) => list.some((x) => x.id === p.id) ? list.map((x) => (x.id === p.id ? p : x)) : [...list, p])
            setForm(null)
          }}
          onDeleted={(id) => { setProjects((list) => list.filter((x) => x.id !== id)); setForm(null) }} />
      )}
    </div>
  )
}
